import base64, glob, hashlib, html, json, os, re, shlex, shutil, subprocess, sys

from nexa.common import *
from nexa.kotlin import activity_source

# izin: id di UI -> daftar (nama izin Android, atribut tambahan)
LEGACY_BT = ' android:maxSdkVersion="30"'
PERM_MAP = {
    "internet": (("INTERNET", ""),),
    "network": (("ACCESS_NETWORK_STATE", ""), ("ACCESS_WIFI_STATE", "")),
    "camera": (("CAMERA", ""),),
    "microphone": (("RECORD_AUDIO", ""), ("MODIFY_AUDIO_SETTINGS", "")),
    "storage": (("READ_EXTERNAL_STORAGE", ' android:maxSdkVersion="32"'),),
    "storage_write": (("WRITE_EXTERNAL_STORAGE", ' android:maxSdkVersion="28"'),),
    "media": (("READ_MEDIA_IMAGES", ""), ("READ_MEDIA_VIDEO", ""), ("READ_MEDIA_AUDIO", "")),
    "location": (("ACCESS_FINE_LOCATION", ""),),
    "location_coarse": (("ACCESS_COARSE_LOCATION", ""),),
    "notifications": (("POST_NOTIFICATIONS", ""),),
    "vibrate": (("VIBRATE", ""),),
    "bluetooth": (("BLUETOOTH", LEGACY_BT), ("BLUETOOTH_ADMIN", LEGACY_BT), ("BLUETOOTH_CONNECT", ""), ("BLUETOOTH_SCAN", "")),
    "nearby": (("NEARBY_WIFI_DEVICES", ""),),
    "wake": (("WAKE_LOCK", ""),),
    "contacts": (("READ_CONTACTS", ""),),
    "calendar": (("READ_CALENDAR", ""), ("WRITE_CALENDAR", "")),
    "phone": (("CALL_PHONE", ""),),
}
BUILD_DIRS = ("dist", "build", "out", "public", "www", ".output/public", "docs", "_site", "site", "web", "static")
MAX_COPY_MB = 180


def tree_size(root):
    total = 0
    for r, dirs, files in os.walk(root):
        dirs[:] = [d for d in dirs if d not in SKIP_DIRS]
        for f in files:
            try:
                total += os.path.getsize(os.path.join(r, f))
            except OSError:
                pass
    return total


def listing_page(work, name):
    """Halaman bawaan bila proyek tidak punya HTML sama sekali: tetap jadi APK yang bisa dibuka."""
    files = []
    for r, dirs, fs in os.walk(work):
        dirs[:] = sorted(d for d in dirs if d not in SKIP_DIRS)
        for f in sorted(fs):
            files.append(os.path.relpath(os.path.join(r, f), work))
    readme = ""
    for cand in ("README.md", "readme.md", "README.txt", "README"):
        fp = os.path.join(work, cand)
        if os.path.isfile(fp):
            try:
                readme = open(fp, encoding="utf-8", errors="replace").read()[:4000]
            except OSError:
                pass
            break
    items = "".join("<li>%s</li>" % html.escape(f) for f in files[:300])
    more = "<li>... dan %d berkas lain</li>" % (len(files) - 300) if len(files) > 300 else ""
    rd = "<section><h2>README</h2><pre>%s</pre></section>" % html.escape(readme) if readme else ""
    return (
        '<!doctype html><html lang="id"><head><meta charset="utf-8">'
        '<meta name="viewport" content="width=device-width,initial-scale=1"><title>%(n)s</title>'
        '<style>*{box-sizing:border-box}body{margin:0;padding:20px;font:15px/1.5 system-ui,sans-serif;background:#f4f3ef;color:#111}'
        'h1{margin:0 0 4px;font-size:24px}p{margin:0 0 16px;color:#555}section{background:#fff;border:2px solid #111;border-radius:12px;'
        'box-shadow:4px 4px 0 #111;padding:14px;margin-bottom:16px}h2{margin:0 0 8px;font-size:12px;letter-spacing:.08em;text-transform:uppercase}'
        'ul{margin:0;padding-left:18px;font:12px/1.7 ui-monospace,monospace;word-break:break-all}pre{margin:0;white-space:pre-wrap;font:12px/1.6 ui-monospace,monospace}</style></head>'
        '<body><h1>%(n)s</h1><p>Dibangun dengan NexaBuild &middot; %(c)d berkas</p>%(r)s'
        '<section><h2>Isi paket</h2><ul>%(i)s%(m)s</ul></section></body></html>'
    ) % {"n": name, "c": len(files), "r": rd, "i": items, "m": more}


def bundle_web(work, name):
    """Siapkan folder web ke assets APK. Tidak pernah gagal hanya karena build web bermasalah."""
    assets = os.path.join(D, "app/src/main/assets")
    os.makedirs(assets, exist_ok=True)
    pk = read_pkg(work)
    scripts = pk.get("scripts") or {}
    built = False
    if os.path.exists(os.path.join(work, "package.json")) and "build" in scripts:
        ok = subprocess.run(["bash", "-c", "cd %s && export CI=false && (%s) && npm run build" % (shlex.quote(work), install_cmd(work))]).returncode == 0
        built = ok
        if not ok:
            print("::warning::'npm run build' gagal. Berkas sumber dipakai apa adanya sebagai situs statis bila ada HTML.")
    out = None
    for d in BUILD_DIRS:
        cand = os.path.join(work, d)
        if os.path.isfile(os.path.join(cand, "index.html")) and (built or d not in ("build", "out")):
            out = cand
            break
    if out is None and os.path.isfile(os.path.join(work, "index.html")):
        out = work
    if out is None:
        out = find_index(work)
    if out is not None and tree_size(out) > MAX_COPY_MB * 1048576:
        print("::warning::Isi web lebih dari %d MB; hanya halaman ringkasan yang dibundel agar APK tetap bisa dipasang." % MAX_COPY_MB)
        out = None
    if out is None:
        page = listing_page(work, name)
        with open(os.path.join(assets, "index.html"), "w", encoding="utf-8") as fh:
            fh.write(page)
        GEN.append("app/src/main/assets/index.html (halaman ringkasan otomatis)")
        print("::notice::Tidak ada index.html yang bisa dipakai. Halaman ringkasan dibuat otomatis agar APK tetap berfungsi.")
    else:
        shutil.copytree(out, assets, dirs_exist_ok=True, ignore=shutil.ignore_patterns(*SKIP_DIRS))
        GEN.append("app/src/main/assets/ (isi web dari %s)" % os.path.relpath(out, work))
    return "https://appassets.androidplatform.net/index.html"



def gen():
    st = json.load(open(STATE))
    kind, work = st["kind"], st["work"]
    pkg = safe_pkg(c["pkg"])
    name = html.escape((c["name"] or "App").strip(), quote=False)
    aab = c["fmt"] in ("aab", "both")
    minify = bool(c["minify"]) and c["var"] == "release"
    color = c["color"] if re.fullmatch(r"#[0-9a-fA-F]{6}", c["color"]) else "#FFD600"
    perms = set(c["perms"])
    url = c["url"]
    print("::group::Berkas proyek")
    # ── Web & pembungkus universal: semua isi ZIP bisa dibuild, index.html tidak wajib ──
    if kind in ("web", "generated") and work != ".":
        url = bundle_web(work, name)
    if url:
        perms.add("internet")
    if "internet" in perms:
        perms.add("network")
    if "location" in perms:
        perms.add("location_coarse")
    if c.get("dwn") or "storage" in perms:
        perms.add("storage_write")
    uses_lines = []
    for p in sorted(perms):
        for perm, extra in PERM_MAP.get(p, ()):
            uses_lines.append('    <uses-permission android:name="android.permission.%s"%s/>' % (perm, extra))
    seen = set()
    uses = "\n".join(x for x in uses_lines if not (x in seen or seen.add(x)))
    orient = {"portrait": "portrait", "landscape": "landscape"}.get(c["orient"], "unspecified")
    def bb(k, v):
        return '        buildConfigField("Boolean", "%s", "%s")\n' % (k, str(bool(v)).lower())
    sc = c.get("sc") or ""
    bcf = "".join(bb(k, c.get(f)) for k, f in (("KIOSK", "kiosk"), ("FULLSCREEN", "fs"), ("KEEP_ON", "kp"), ("ZOOM", "zm"), ("EXTERNAL", "ex"), ("OFFLINE", "of"), ("PTR", "pt")))
    bcf += '        buildConfigField("String", "STATUS_COLOR", %s)\n' % ktq(sc if re.fullmatch(r"#[0-9a-fA-F]{6}", sc) else "")
    bcf += '        buildConfigField("String", "USER_AGENT", %s)\n' % ktq(c.get("ua") or "")
    for ln in (c.get("bc") or "").splitlines():
        if "=" in ln:
            k, v = ln.split("=", 1)
            k = re.sub(r"[^A-Z0-9_]", "_", k.strip().upper())
            if k:
                bcf += '        buildConfigField("String", "%s", %s)\n' % (k, ktq(v.strip()))
    fl = [re.sub(r"[^a-z0-9]", "", x.strip().lower()) for x in (c.get("flv") or "").split(",")]
    fl = [x for x in fl if x and x[0].isalpha()]
    flv = ""
    if fl:
        flv = 'flavorDimensions += "tier"\n    productFlavors {\n' + "".join(
            '        create("%s") { dimension = "tier"; applicationIdSuffix = ".%s" }\n' % (x, x) for x in fl) + "    }"
    w("settings.gradle.kts", """pluginManagement { repositories { google(); mavenCentral(); gradlePluginPortal() } }
dependencyResolutionManagement { repositories { google(); mavenCentral() } }
rootProject.name = "app"
include(":app")
""")
    w("build.gradle.kts", """plugins {
    id("com.android.application") version "8.9.1" apply false
    id("org.jetbrains.kotlin.android") version "2.2.20" apply false
}
""")
    w("gradle.properties", "org.gradle.jvmargs=-Xmx3g\nandroid.useAndroidX=true\nandroid.nonTransitiveRClass=true\n")
    w("app/build.gradle.kts", """plugins {
    id("com.android.application")
    id("org.jetbrains.kotlin.android")
}
android {
    namespace = "@PKG@"
    compileSdk = 36
    defaultConfig {
        applicationId = "@PKG@"
        minSdk = @MIN@
        targetSdk = 36
        versionCode = @VC@
        versionName = "@VN@"
        buildConfigField("String", "APP_URL", @URL@)
@BCF@    }
    buildTypes {
        release {
            isMinifyEnabled = @MF@
            isShrinkResources = @MF@
            proguardFiles(getDefaultProguardFile("proguard-android-optimize.txt"), "proguard-rules.pro")
        }
    }
    buildFeatures { buildConfig = true }
    @FLV@
    compileOptions {
        sourceCompatibility = JavaVersion.VERSION_17
        targetCompatibility = JavaVersion.VERSION_17
    }
    kotlinOptions { jvmTarget = "17" }
    splits {
        abi {
            isEnable = @ABI@
            reset()
            include("arm64-v8a", "armeabi-v7a", "x86_64")
            isUniversalApk = true
        }
    }
}
dependencies {
    implementation("androidx.webkit:webkit:1.11.0")
    implementation("androidx.swiperefreshlayout:swiperefreshlayout:1.1.0")
    implementation("androidx.core:core-ktx:1.15.0")
}
""", PKG=pkg, MIN=min(max(int(c["min"]), 26), 34), VC=min(max(int(c["vc"]), 1), 2100000000), VN=clean_vn(c["vn"]),
        URL=ktq(url), MF=str(minify).lower(), ABI=str(bool(c["abi"]) and not aab).lower(), BCF=bcf, FLV=flv)
    w("app/proguard-rules.pro", "# No blanket keep or dontwarn rules; R8 reports real shrinker issues.\n")
    compat = c.get("compat", True) is not False
    cleartext = "true" if (compat or str(url or "").lower().startswith("http://")) else "false"
    w("app/src/main/AndroidManifest.xml", """<manifest xmlns:android="http://schemas.android.com/apk/res/android">
@USES@
    <application android:allowBackup="false" android:usesCleartextTraffic="@CLEAR@" android:label="@string/app_name" android:icon="@mipmap/ic_launcher" android:roundIcon="@mipmap/ic_launcher" android:theme="@style/AppTheme">
        <activity android:name=".MainActivity" android:exported="true" android:screenOrientation="@OR@">
            <intent-filter>
                <action android:name="android.intent.action.MAIN"/>
                <category android:name="android.intent.category.LAUNCHER"/>
            </intent-filter>
        </activity>
    </application>
</manifest>
""", USES=uses, OR=orient, CLEAR=cleartext)
    w("app/src/main/kotlin/" + pkg.replace(".", "/") + "/MainActivity.kt", activity_source(pkg, c, perms))
    if c.get("of"):
        w("app/src/main/assets/__offline.html", '<!doctype html><meta name="viewport" content="width=device-width,initial-scale=1"><body style="font-family:sans-serif;display:grid;place-items:center;min-height:100vh;margin:0;text-align:center"><div><h2>Tidak ada koneksi</h2><p>Periksa internet lalu coba lagi.</p><button style="padding:12px 20px;font-size:16px" onclick="history.back()">Coba lagi</button></div>')
    w("app/src/main/res/values/strings.xml", '<resources><string name="app_name" formatted="false">@N@</string></resources>\n', N=name)
    def hexc(v, d):
        return v if re.fullmatch(r"#[0-9a-fA-F]{6}", v or "") else d
    w("app/src/main/res/values/colors.xml",
      '<resources><color name="ic_bg">@A@</color><color name="app_bg">@B@</color><color name="splash_bg">@S@</color></resources>\n',
      A=hexc(c.get("icbg"), color), B=color, S=hexc(c.get("spc"), color))
    if c.get("spl"):
        w("app/src/main/res/drawable/splash_bg.xml", """<layer-list xmlns:android="http://schemas.android.com/apk/res/android">
    <item><color android:color="@color/splash_bg"/></item>
    <item android:gravity="center" android:width="96dp" android:height="96dp" android:drawable="@drawable/ic_fg"/>
</layer-list>
""")
    w("app/src/main/res/values/themes.xml", """<resources>
    <style name="AppTheme" parent="android:Theme.Material.Light.NoActionBar">
        <item name="android:windowBackground">@WIN@</item>
    </style>
</resources>
""", WIN="@drawable/splash_bg" if c.get("spl") else "@color/app_bg")
    custom_icon = os.path.isfile(os.path.join(os.environ.get("GITHUB_WORKSPACE", os.getcwd()), "assets", "icon.png"))
    if custom_icon and process_icon(hexc(c.get("icbg"), color), bg_name="nexa_icon_bg"):
        GEN.append("adaptive icon + launcher mipmaps (ikon kustom)")
        print("  + ikon kustom dipasang untuk adaptive launcher dan semua density")
    else:
        w("app/src/main/res/drawable/ic_fg.xml", """<vector xmlns:android="http://schemas.android.com/apk/res/android"
    android:width="108dp" android:height="108dp" android:viewportWidth="108" android:viewportHeight="108">
    <path android:fillColor="#FFFFFF" android:pathData="M34,34h40a6,6 0 0 1 6,6v28a6,6 0 0 1 -6,6h-40a6,6 0 0 1 -6,-6v-28a6,6 0 0 1 6,-6z"/>
</vector>
""")
        w("app/src/main/res/mipmap-anydpi-v26/ic_launcher.xml", """<adaptive-icon xmlns:android="http://schemas.android.com/apk/res/android">
    <background android:drawable="@color/ic_bg"/>
    <foreground android:drawable="@drawable/ic_fg"/>
</adaptive-icon>
""")
    os.makedirs(D, exist_ok=True)
    json.dump(GEN, open(D + "/.gen", "w"))
    print("::endgroup::")
    print("Dibuat:", ", ".join(os.path.basename(x.split(" ")[0].rstrip("/")) for x in GEN))


