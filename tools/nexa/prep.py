import base64, glob, hashlib, html, json, os, re, shlex, shutil, subprocess, sys

from nexa.common import *


def unzip(z=None):
    import zipfile
    if z is None:
        z = c.get("zip", "")
        if not re.match(r"^uploads/[\w.-]+\.zip$", z):
            fail("File ZIP tidak ditemukan di repo. Unggah ulang dari tab Build.")
        parts = sorted(glob.glob(z + ".p[0-9][0-9][0-9]"))
        if parts and not os.path.exists(z):  # ZIP besar diunggah per bagian, disatukan di sini
            print("Menyatukan %d bagian ZIP" % len(parts))
            with open(z, "wb") as joined:
                for part in parts:
                    with open(part, "rb") as src:
                        shutil.copyfileobj(src, joined, 1024 * 1024)
        if not os.path.exists(z):
            fail("File ZIP tidak ditemukan di repo. Unggah ulang dari tab Build.")
    print("::group::Mengekstrak ZIP")
    os.makedirs(W, exist_ok=True)
    root = os.path.realpath(W)
    with zipfile.ZipFile(z) as archive:
        members = archive.infolist()
        if len(members) > 300000:
            fail("ZIP memiliki terlalu banyak entri (maksimal 300.000).")
        expanded = sum(x.file_size for x in members)
        if expanded > 6 * 1073741824:
            fail("Ukuran hasil ekstraksi ZIP melebihi batas 6 GB (kapasitas disk runner GitHub).")
        skipped = 0
        for member in members:
            if member.flag_bits & 0x1:
                fail("ZIP dilindungi password sehingga tidak bisa dibaca. Ekspor ulang tanpa password: %s" % member.filename[:120])
            target = os.path.realpath(os.path.join(W, member.filename))
            mode = (member.external_attr >> 16) & 0o170000
            # Entri berbahaya (keluar folder / symlink) dilewati, bukan menggagalkan seluruh build.
            if (target != root and not target.startswith(root + os.sep)) or mode == 0o120000:
                skipped += 1
                continue
            archive.extract(member, W)
        if skipped:
            print("::warning::%d entri ZIP yang tidak aman (jalur keluar folder / symlink) dilewati; sisanya tetap dibuild." % skipped)
    items = [x for x in os.listdir(W) if x != "__MACOSX"]
    print("Isi ZIP:", ", ".join(items[:12]))
    print("::endgroup::")
    one = os.path.join(W, items[0]) if len(items) == 1 else ""
    return one if one and os.path.isdir(one) else W


def fetchzip():
    import zipfile
    url = (c.get("src") or "").strip()
    if not re.match(r"^https://\S+$", url):
        fail("URL ZIP wajib menggunakan HTTPS.")
    print("::group::Mengunduh ZIP")
    sh("curl", "-fL", "--proto", "=https", "--proto-redir", "=https", "--max-redirs", "5",
       "--connect-timeout", "20", "--max-time", "300", "--max-filesize", "209715200", "-o", "dl.zip", url)
    print("::endgroup::")
    if not zipfile.is_zipfile("dl.zip"):
        fail("Tautan itu bukan file ZIP yang valid.")
    return unzip("dl.zip")


def prep():
    sr = c.get("sr")
    if sr not in ("scratch", "repo", "zip", "ziplink"):
        fail("Konfigurasi sumber proyek tidak dikenali. Sinkronkan repo build dengan template terbaru (tombol di tab Build).")
    sub = (c.get("sub") or "").strip().strip("/")
    if sub and (".." in sub.split("/") or not re.fullmatch(r"[\w. @+/-]+", sub)):
        fail("Subfolder tidak valid.")
    c["sub"] = sub
    ref = (c.get("ref") or "").strip()
    if ref and not re.fullmatch(r"[\w./@+-]+", ref):
        fail("Nama branch atau tag tidak valid.")
    if c.get("args"):
        try:
            arg_tokens = shlex.split(c["args"])
        except ValueError as e:
            fail("Format argumen build tidak valid: %s" % e)
        if any("\x00" in token for token in arg_tokens):
            fail("Argumen build mengandung karakter NUL.")
    else:
        arg_tokens = []
    kind, work = "generated", "."
    if sr in ("repo", "zip", "ziplink"):
        root = W
        if sr == "zip":
            root = unzip()
        elif sr == "ziplink":
            root = fetchzip()
        else:
            url = (c.get("src") or "").strip()
            if not re.match(r"^https://[\w.-]+/[\w./~-]+$", url):
                fail("URL repo tidak valid. Gunakan alamat https.")
            tok = os.environ.get("SRC_TOKEN")
            if tok and url.startswith("https://github.com/"):
                url = url.replace("https://", "https://x-access-token:%s@" % tok, 1)
            print("::group::Mengambil repo")
            sh("git", "clone", "--depth", "1", *(["--branch", c["ref"]] if c.get("ref") else []), url, W)
            print("::endgroup::")
        work = os.path.join(root, c.get("sub") or "").rstrip("/")
        if not os.path.isdir(work):
            fail("Subfolder tidak ditemukan.")
        kind = c.get("kind") or detect(work)
        if kind not in ("web", "flutter", "capacitor", "rn", "gradle", "generated"):
            print("::warning::Jenis proyek '%s' tidak dikenal; memakai pembungkus universal." % kind)
            kind = "generated"
        print("Jenis proyek:", kind)
    json.dump({"kind": kind, "work": work}, open(STATE, "w"))
    with open(os.environ["GITHUB_OUTPUT"], "a") as output:
        output.write("kind=%s\n" % kind)
        output.write("work_b64=%s\n" % base64.b64encode(work.encode("utf-8")).decode("ascii"))
    V = c["var"].capitalize()
    aab, both = c["fmt"] == "aab", c["fmt"] == "both"
    task = ("assemble%s bundle%s" % (V, V)) if both else ("bundle" if aab else "assemble") + V
    args = " ".join(shlex.quote(token) for token in arg_tokens)
    me = 'python3 "$GITHUB_WORKSPACE/tools/generate.py"'
    qwork = shlex.quote(work)
    gw = "./gradlew %s %s --no-daemon --console=plain --stacktrace" % (task, args)
    native = "gradle -p %s %s %s --no-daemon --console=plain --stacktrace" % (D, task, args)
    split = "--split-per-abi" if c.get("abi") and not (aab or both) else ""

    def fl(b):
        return "flutter build %s --%s --build-name %s --build-number %d %s %s" % (
            b, c["var"], shlex.quote(clean_vn(c.get("vn"))), int(c.get("vc") or 1), split if b == "apk" else "", args)

    fcmd = "\n".join(fl(b) for b in (["apk", "appbundle"] if both else ["appbundle"] if aab else ["apk"]))
    scripts = {
        "generated": native,
        "web": native,
        "gradle": 'cd %s\n%s patch "$PWD"\nif [ -f gradlew ]; then chmod +x gradlew; %s; else gradle %s %s --no-daemon --console=plain --stacktrace; fi' % (qwork, me, gw, task, args),
        "capacitor": 'cd %s\n(npm ci || npm install)\nnpm run build --if-present\n([ -d android ] || npx cap add android)\nnpx cap sync android\n%s patch "$PWD/android"\ncd android\nchmod +x gradlew\n%s' % (qwork, me, gw),
        "rn": 'cd %s\n(npm ci || npm install)\n[ -d android ] || npx expo prebuild --platform android --no-install\n%s patch "$PWD/android"\ncd android\nchmod +x gradlew\n%s' % (qwork, me, gw),
        "flutter": 'cd %s\n[ -d android ] || flutter create --platforms=android .\n%s patch "$PWD/android"\nflutter pub get\n%s' % (qwork, me, fcmd),
    }
    open(".build.sh", "w").write("set -e\n" + scripts[kind].replace("(npm ci || npm install)", "(" + install_cmd(work) + ")") + "\n")


