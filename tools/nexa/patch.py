import base64, glob, hashlib, html, json, os, re, shlex, shutil, subprocess, sys

from nexa.common import *


def patch(d):
    d = os.path.abspath(d)
    files = [f for f in glob.glob(d + "/**/build.gradle*", recursive=True) if "node_modules" not in f]
    files.sort(key=lambda f: ("/app/" not in f, len(f)))
    app = None
    for f in files:
        text = open(f).read()
        if "com.android.application" in text or ("applicationId" in text and "versionCode" in text):
            app = f
            break
    if not app:
        fail("Modul Android application tidak ditemukan. Pastikan proyek memiliki applicationId dan versionCode di build.gradle.")

    module = os.path.dirname(app)
    app_text = open(app).read()
    pkg_match = re.search(r'applicationId\s*=?\s*["\']([^"\']+)["\']', app_text)
    if c.get("ov") is not False and c.get("ps"):
        actual_pkg = safe_pkg(c["pkg"])
    elif pkg_match:
        actual_pkg = pkg_match.group(1)
    else:
        manifest_match = None
        for manifest in glob.glob(d + "/**/src/main/AndroidManifest.xml", recursive=True):
            manifest_match = re.search(r'\bpackage="([^"]+)"', open(manifest).read())
            if manifest_match:
                break
        ns_match = re.search(r'namespace\s*=?\s*["\']([^"\']+)["\']', app_text)
        actual_pkg = manifest_match.group(1) if manifest_match else (ns_match.group(1) if ns_match else safe_pkg(c["pkg"]))
    workspace = os.environ.get("GITHUB_WORKSPACE", os.getcwd())
    with open(os.path.join(workspace, ".nexa-package"), "w") as package_file:
        package_file.write(actual_pkg)

    if c.get("ov") is not False:
        t = open(app).read()
        if c.get("ps"):
            t = re.sub(r'(applicationId\s*=?\s*)["\'][^"\']*["\']',
                       lambda m: m.group(1) + '"' + safe_pkg(c["pkg"]) + '"', t)
        # Always advance version metadata so an update can replace the installed APK.
        t = re.sub(r'(versionCode\s*=?\s*)\d[\d_]*', lambda m: m.group(1) + str(int(c["vc"])), t)
        t = re.sub(r'(versionName\s*=?\s*)["\'][^"\']*["\']',
                   lambda m: m.group(1) + '"' + clean_vn(c["vn"]) + '"', t)
        open(app, "w").write(t)

        nm = html.escape(c["name"], quote=False)
        nm_attr = html.escape(c["name"], quote=True)
        for mf in glob.glob(d + "/**/src/main/AndroidManifest.xml", recursive=True):
            x = open(mf).read()
            if "node_modules" in mf or "<application" not in x:
                continue
            if 'android:label="@string/app_name"' in x:
                values_dir = os.path.join(module, "src", "main", "res", "values")
                os.makedirs(values_dir, exist_ok=True)
                found = False
                for sf in glob.glob(os.path.join(values_dir, "*.xml")):
                    st = open(sf).read()
                    if not re.search(r'<string name="app_name"', st):
                        continue
                    st = re.sub(r'<string name="app_name"([^>]*)>',
                                lambda m: '<string name="app_name"' + re.sub(r'\s+formatted="[^"]*"', '', m.group(1)) + ' formatted="false">', st)
                    st = re.sub(r'(<string name="app_name"[^>]*>)[^<]*',
                                lambda m: m.group(1) + nm, st)
                    open(sf, "w").write(st)
                    found = True
                    break
                if not found:
                    with open(os.path.join(values_dir, "strings.xml"), "w") as strings:
                        strings.write('<resources><string name="app_name" formatted="false">%s</string></resources>\n' % nm)
            else:
                x = re.sub(r'android:label="[^"@][^"]*"',
                           lambda m: 'android:label="%s"' % nm_attr, x, count=1)
                open(mf, "w").write(x)
    else:
        t = open(app).read()
        t = re.sub(r'(versionCode\s*=?\s*)\d[\d_]*', lambda m: m.group(1) + str(int(c["vc"])), t)
        t = re.sub(r'(versionName\s*=?\s*)["\'][^"\']*["\']',
                   lambda m: m.group(1) + '"' + clean_vn(c["vn"]) + '"', t)
        open(app, "w").write(t)
        print("Nama/package dipertahankan; versionCode dan versionName tetap diperbarui")

    icon_src = os.path.join(os.environ.get("GITHUB_WORKSPACE", os.getcwd()), "assets", "icon.png")
    res_root = os.path.join(module, "src", "main", "res")
    if os.path.isfile(icon_src) and process_icon(c.get("icbg") or c.get("color") or "#FFD600", res_root,
                                                 fg_name="nexa_ic_fg", bg_name="nexa_icon_bg"):
        manifest_updated = False
        for mf in glob.glob(d + "/**/src/main/AndroidManifest.xml", recursive=True):
            if "node_modules" in mf:
                continue
            x = open(mf).read()
            if "<application" not in x:
                continue
            if re.search(r'android:icon="[^"]*"', x):
                x = re.sub(r'android:icon="[^"]*"', 'android:icon="@mipmap/ic_launcher"', x, count=1)
            else:
                x = re.sub(r'<application\b', '<application android:icon="@mipmap/ic_launcher"', x, count=1)
            if re.search(r'android:roundIcon="[^"]*"', x):
                x = re.sub(r'android:roundIcon="[^"]*"', 'android:roundIcon="@mipmap/ic_launcher"', x, count=1)
            else:
                x = re.sub(r'<application\b', '<application android:roundIcon="@mipmap/ic_launcher"', x, count=1)
            open(mf, "w").write(x)
            manifest_updated = True
        if not manifest_updated:
            fail("Ikon kustom tidak dapat dipasang: AndroidManifest.xml tidak memiliki tag application.")
        print("Ikon kustom diterapkan ke modul:", module)

    print("Metadata diterapkan:", c["name"], c["vn"], c["vc"])
