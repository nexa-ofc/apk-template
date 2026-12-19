import base64, glob, hashlib, html, json, os, re, shlex, shutil, struct, subprocess, sys, zipfile

from nexa.common import *


def strip_existing_signatures(src, dst):
    """Remove prior JAR/APK signatures before applying the NexaBuild signing key."""
    import zipfile
    with zipfile.ZipFile(src, "r") as zin, zipfile.ZipFile(dst, "w") as zout:
        for item in zin.infolist():
            name = item.filename
            upper = name.upper()
            if upper.startswith("META-INF/") and upper.count("/") == 1 and upper.endswith((".RSA", ".DSA", ".EC", ".SF", ".MF")):
                continue
            with zin.open(item, "r") as source, zout.open(item, "w") as target:
                shutil.copyfileobj(source, target, 1024 * 1024)


def sign(f, dst, ext, ks, kp, al):
    unsigned = dst + ".unsigned"
    strip_existing_signatures(f, unsigned)
    if ext == "aab":
        shutil.copy(unsigned, dst)
        sh("jarsigner", "-keystore", ks, "-storepass", kp, "-keypass", kp, dst, al)
        sh("jarsigner", "-verify", dst)
        os.remove(unsigned)
        return
    bt = sorted(glob.glob(os.environ.get("ANDROID_HOME", "/usr/local/lib/android/sdk") + "/build-tools/*"))[-1]
    tmp = dst + ".aligned"
    sh(bt + "/zipalign", "-f", "-P", "16", "4", unsigned, tmp)
    sh(bt + "/apksigner", "sign", "--ks", ks, "--ks-pass", "pass:" + kp, "--key-pass", "pass:" + kp,
       "--ks-key-alias", al, "--v1-signing-enabled", "true", "--v2-signing-enabled", "true",
       "--v3-signing-enabled", "true", "--v4-signing-enabled", "false", "--out", dst, tmp)
    sh(bt + "/apksigner", "verify", "--verbose", "--print-certs", dst)
    sh(bt + "/zipalign", "-c", "-P", "16", "-v", "4", dst)
    os.remove(tmp)
    os.remove(unsigned)


def badging(f):
    import zipfile
    info = {"pkg": "", "vn": "", "vc": "", "targetSdk": "", "label": "", "icon": "", "assets": 0, "perms": [], "risk": []}
    try:
        bt = sorted(glob.glob(os.environ.get("ANDROID_HOME", "/usr/local/lib/android/sdk") + "/build-tools/*"))[-1]
        out = subprocess.run([bt + "/aapt2", "dump", "badging", f], capture_output=True, text=True).stdout
        m = re.search(r"package: name='([^']*)' versionCode='(\d*)' versionName='([^']*)'", out)
        if m:
            info["pkg"], info["vc"], info["vn"] = m.groups()
        lb = re.search(r"application-label:'([^']*)'", out)
        info["label"] = lb.group(1) if lb else ""
        icons = re.findall(r"application-icon(?:-\d+)?:'([^']+)'", out)
        info["icon"] = icons[0] if icons else ""
        info["perms"] = sorted(set(re.findall(r"uses-permission(?:-sdk-23)?: name='([^']+)'", out)))
        tree = subprocess.run([bt + "/aapt2", "dump", "xmltree", f, "AndroidManifest.xml"], capture_output=True, text=True).stdout
        risk_names = ("READ_SMS", "RECEIVE_SMS", "SEND_SMS", "READ_CALL_LOG", "WRITE_CALL_LOG",
                      "BIND_ACCESSIBILITY_SERVICE", "BIND_NOTIFICATION_LISTENER_SERVICE",
                      "REQUEST_INSTALL_PACKAGES", "MANAGE_EXTERNAL_STORAGE", "SYSTEM_ALERT_WINDOW")
        info["risk"] = sorted(x for x in risk_names if x in tree or "android.permission." + x in info["perms"])
    except Exception as e:
        print("aapt2 tidak tersedia:", e)
    with zipfile.ZipFile(f) as archive:
        info["assets"] = len([n for n in archive.namelist() if n.startswith("assets/")])
    return info




def elf_load_alignments(data):
    if len(data) < 64 or data[:4] != b"\x7fELF":
        return []
    cls, encoding = data[4], data[5]
    endian = "<" if encoding == 1 else ">" if encoding == 2 else None
    if not endian:
        return []
    try:
        if cls == 1:
            phoff = struct.unpack_from(endian + "I", data, 28)[0]
            phentsize, phnum = struct.unpack_from(endian + "HH", data, 42)
            fmt = endian + "IIIIIIII"
        elif cls == 2:
            phoff = struct.unpack_from(endian + "Q", data, 32)[0]
            phentsize, phnum = struct.unpack_from(endian + "HH", data, 54)
            fmt = endian + "IIQQQQQQ"
        else:
            return []
        if phentsize < struct.calcsize(fmt) or phnum > 4096:
            return []
        aligns = []
        for i in range(phnum):
            off = phoff + i * phentsize
            if off + struct.calcsize(fmt) > len(data):
                return []
            values = struct.unpack_from(fmt, data, off)
            if values[0] == 1:
                aligns.append(values[-1])
        return aligns
    except (struct.error, IndexError):
        return []


def audit_native_libraries(path):
    bad, count = [], 0
    with zipfile.ZipFile(path) as archive:
        for name in archive.namelist():
            if not name.endswith(".so"):
                continue
            count += 1
            aligns = elf_load_alignments(archive.read(name))
            if not aligns:
                bad.append(name + " (ELF alignment tidak dapat dibaca)")
            elif any(value < 16384 for value in aligns):
                bad.append(name + " (PT_LOAD alignment " + ",".join(str(x) for x in aligns) + ")")
    return count, bad


def audit_bundle_alignment(path):
    with zipfile.ZipFile(path) as archive:
        has_native = any(name.endswith(".so") for name in archive.namelist())
    if not has_native:
        return "no-native-libraries"
    jar = os.environ.get("BUNDLETOOL_JAR", "")
    if not jar or not os.path.isfile(jar):
        return "bundletool-unavailable"
    result = subprocess.run(["java", "-jar", jar, "dump", "config", "--bundle=" + path],
                            capture_output=True, text=True)
    if result.returncode:
        return "bundletool-error"
    if "PAGE_ALIGNMENT_16K" in result.stdout:
        return "PAGE_ALIGNMENT_16K"
    if "PAGE_ALIGNMENT_4K" in result.stdout:
        return "PAGE_ALIGNMENT_4K"
    return "alignment-unknown"




def bundle_manifest(path):
    jar = os.environ.get("BUNDLETOOL_JAR", "")
    if not jar or not os.path.isfile(jar):
        return {}
    result = subprocess.run(["java", "-jar", jar, "dump", "manifest", "--bundle=" + path, "--module=base"],
                            capture_output=True, text=True)
    if result.returncode:
        print("::warning::Bundletool tidak dapat membaca manifest AAB %s: %s" % (os.path.basename(path), result.stderr[-500:]))
        return {}
    out = result.stdout
    def attr(pattern):
        match = re.search(pattern, out)
        return match.group(1) if match else ""
    return {
        "pkg": attr(r'\bpackage=["\']([^"\']+)["\']'),
        "vc": attr(r'android:versionCode=["\'](\d+)["\']'),
        "vn": attr(r'android:versionName=["\']([^"\']*)["\']'),
        "targetSdk": attr(r'android:targetSdkVersion=["\'](\d+)["\']'),
    }


def sha256_file(path):
    digest = hashlib.sha256()
    with open(path, "rb") as stream:
        for chunk in iter(lambda: stream.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def collect():
    kind = os.environ.get("BUILD_KIND", "")
    base = os.environ.get("RAW_DIR", "raw")
    if not kind:
        fail("BUILD_KIND tidak diberikan ke proses signing.")
    exts = ["apk", "aab"] if c["fmt"] == "both" else ["aab" if c["fmt"] == "aab" else "apk"]
    ks, kp, al = keystore()
    if os.path.isdir("dist"):
        shutil.rmtree("dist")
    os.makedirs("dist", exist_ok=True)
    print("::group::Penandatanganan")
    for ext in exts:
        pattern = os.path.join(glob.escape(base), "**", "*." + ext)
        fs = [f for f in sorted(glob.glob(pattern, recursive=True)) if "androidTest" not in f]
        if not fs:
            print("Isi folder outputs:")
            found = subprocess.run(["find", base, "-path", "*outputs*", "-type", "f"], capture_output=True, text=True)
            print("\n".join(found.stdout.splitlines()[:40]))
            fail("Output %s tidak ditemukan. Build Gradle selesai tetapi tidak menghasilkan berkas itu. Cek varian dan format yang dipilih." % ext.upper())
        for f in fs:
            b = os.path.basename(f)
            n = clean_out(c.get("out")) + ("-" + b[:-len(ext) - 1].replace("-unsigned", "") if len(fs) > 1 else "")
            dst = "dist/%s.%s" % (n, ext)
            sign(f, dst, ext, ks, kp, al)
            print("Ditandatangani ulang dengan kunci NexaBuild:", dst)
    print("::endgroup::")
    for x in glob.glob("dist/*.idsig"):
        os.remove(x)
    apk = []
    aab_meta = []
    if "apk" in exts:
        print("::group::Validasi APK")
        for f in sorted(glob.glob("dist/*.apk")):
            b = badging(f)
            b["n"] = os.path.basename(f)
            if not b["pkg"] or not b["vc"]:
                fail("Metadata APK tidak terbaca setelah signing: %s" % b["n"])
            if int(b["vc"]) != int(c["vc"]):
                print("::warning::versionCode APK %s adalah %s (diminta %s). APK tetap sah dan bisa dipasang; angka dari proyek dipakai." % (b["n"], b["vc"], c["vc"]))
            if not b["icon"]:
                print("::warning::Launcher icon tidak terbaca di %s. APK tetap sah; ikon bawaan sistem akan dipakai." % b["n"])
            if b["risk"]:
                print("::warning::APK %s mendeklarasikan izin sensitif: %s. Tinjau alasan penggunaan dan Play Protect sebelum distribusi." % (b["n"], ", ".join(b["risk"])))
            native_count, native_bad = audit_native_libraries(f)
            if native_bad:
                print("::warning::Library native belum lolos alignment ELF 16 KB pada %s: %s" % (b["n"], "; ".join(native_bad)))
            if b["targetSdk"] and int(b["targetSdk"]) < 36:
                print("::warning::APK %s menargetkan API %s; aplikasi baru/update Google Play perlu target API 36 atau lebih tinggi sejak 31 Agustus 2026." % (b["n"], b["targetSdk"]))
            apk.append(b)
            print(b["n"], b["pkg"], b["vn"], b["vc"], b["label"], "icon:", b["icon"], "aset:", b["assets"], "permissions:", len(b["perms"]))
        print("::endgroup::")
        if kind == "web" and any(x["assets"] == 0 for x in apk):
            fail("APK tidak memuat berkas web. Proyek tidak ikut terbundel.")
    if "aab" in exts:
        import zipfile
        for f in sorted(glob.glob("dist/*.aab")):
            try:
                with zipfile.ZipFile(f) as bundle:
                    names = set(bundle.namelist())
                    if bundle.testzip() or "BundleConfig.pb" not in names or not any(n.startswith("base/manifest/") for n in names):
                        fail("AAB tidak valid atau manifest base tidak ditemukan: %s" % os.path.basename(f))
                native_count, native_bad = audit_native_libraries(f)
                if native_bad:
                    print("::warning::Library native AAB belum lolos alignment ELF 16 KB: %s" % "; ".join(native_bad))
                alignment = audit_bundle_alignment(f)
                if alignment not in ("PAGE_ALIGNMENT_16K", "no-native-libraries"):
                    print("::warning::AAB %s meminta/menunjukkan %s untuk native library; targetkan PAGE_ALIGNMENT_16K sebelum publikasi." % (os.path.basename(f), alignment))
                manifest = bundle_manifest(f)
                if manifest:
                    aab_meta.append(manifest)
                    if manifest.get("vc") and int(manifest["vc"]) != int(c["vc"]):
                        print("::warning::versionCode AAB %s adalah %s (diminta %s)." % (os.path.basename(f), manifest["vc"], c["vc"]))
                    if manifest.get("targetSdk") and int(manifest["targetSdk"]) < 36:
                        print("::warning::AAB %s menargetkan API %s; Google Play memerlukan target API 36 atau lebih tinggi sejak 31 Agustus 2026." % (os.path.basename(f), manifest["targetSdk"]))
            except zipfile.BadZipFile:
                fail("AAB bukan arsip ZIP yang valid: %s" % os.path.basename(f))
    files = [{"n": os.path.basename(f), "size": os.path.getsize(f),
              "sha": sha256_file(f)} for f in sorted(glob.glob("dist/*"))]
    gen_file = os.path.join(base, "nexa-gen.json")
    if os.path.isfile(gen_file) and os.path.getsize(gen_file) > 65536:
        fail("Metadata generator terlalu besar.")
    gen = json.load(open(gen_file)) if os.path.isfile(gen_file) else []
    if not isinstance(gen, list) or any(not isinstance(x, str) for x in gen):
        fail("Metadata generator tidak valid.")
    package_file = os.path.join(base, "nexa-package.txt")
    if os.path.isfile(package_file) and os.path.getsize(package_file) > 256:
        fail("Package ID metadata terlalu panjang.")
    package_from_patch = open(package_file).read().strip() if os.path.isfile(package_file) else ""
    fallback_pkg = safe_pkg(c["pkg"]) if ((c.get("ps") and c.get("ov") is not False) or kind in ("generated", "web")) else c["pkg"]
    actual_pkg = apk[0]["pkg"] if apk else ((aab_meta[0].get("pkg") if aab_meta else "") or package_from_patch or fallback_pkg)
    actual_vn = apk[0]["vn"] if apk else ((aab_meta[0].get("vn") if aab_meta else "") or clean_vn(c["vn"]))
    actual_vc = int(apk[0]["vc"]) if apk and str(apk[0]["vc"]).isdigit() else (int(aab_meta[0]["vc"]) if aab_meta and str(aab_meta[0].get("vc", "")).isdigit() else int(c["vc"]))
    actual_name = (apk[0]["label"] or c["name"]) if apk else c["name"]
    info = {"name": actual_name, "pkg": actual_pkg, "vn": actual_vn,
            "vc": actual_vc, "build_id": c.get("build_id", ""),
            "kind": kind, "files": files, "gen": gen, "apk": apk, "aab": aab_meta}
    os.makedirs(D, exist_ok=True)
    open(D + "/.notes", "w").write((c.get("notes") or "Build " + os.environ["RUN"]) + "\n\n<!--nexa:" + json.dumps(info) + "-->\n")
    print("::group::Ringkasan")
    for f in files:
        print(f["n"], f["size"], "bytes", f["sha"])
    print("::endgroup::")
    open(os.environ["GITHUB_OUTPUT"], "a").write("tag=v%s-%s\n" % (clean_vn(c["vn"]), os.environ["RUN"]))


