import base64, glob, hashlib, html, json, os, re, shlex, shutil, subprocess, sys

c = json.loads(os.environ["CFG"])
D, W, STATE = "build_app", "src_work", ".nexa.json"
GEN = []


def sh(*a):
    subprocess.run(list(a), check=True)


def fail(m):
    print("::error::" + m)
    sys.exit(1)


def w(p, t, **k):
    for a, b in k.items():
        t = t.replace("@" + a + "@", str(b))
    GEN.append(p)
    print("  +", p)
    p = os.path.join(D, p)
    os.makedirs(os.path.dirname(p), exist_ok=True)
    open(p, "w").write(t)


SKIP_DIRS = ("node_modules", ".git", "__pycache__", "vendor", ".svelte-kit", ".next", ".nuxt", ".cache", ".gradle", "build_app")


def read_pkg(r):
    """package.json yang rusak tidak boleh menggagalkan build: dianggap kosong."""
    try:
        data = json.load(open(os.path.join(r, "package.json"), encoding="utf-8"))
        return data if isinstance(data, dict) else {}
    except Exception:
        return {}


def find_index(r):
    """Cari index.html terdekat dengan akar proyek (abaikan node_modules dan sejenisnya)."""
    best = None
    for root_dir, dirs, files in os.walk(r):
        dirs[:] = sorted(d for d in dirs if d not in SKIP_DIRS)
        if "index.html" in files:
            depth = os.path.relpath(root_dir, r).count(os.sep) if root_dir != r else -1
            if best is None or depth < best[0]:
                best = (depth, root_dir)
    return best[1] if best else None


def detect(r):
    """Selalu mengembalikan jenis proyek. Apa pun isinya, minimal dibungkus sebagai aplikasi universal."""
    has = lambda f: os.path.exists(os.path.join(r, f))
    pk = read_pkg(r)
    deps = {**(pk.get("dependencies") or {}), **(pk.get("devDependencies") or {})}
    if has("pubspec.yaml"):
        return "flutter"
    if any(has("capacitor.config." + e) for e in ("ts", "json", "js")) or "@capacitor/core" in deps:
        return "capacitor"
    if "react-native" in deps or "expo" in deps:
        return "rn"
    if has("gradlew") or has("settings.gradle") or has("settings.gradle.kts"):
        return "gradle"
    if has("package.json") or has("index.html") or find_index(r):
        return "web"
    return "generated"


def persist_key(enc):
    """Persist the encrypted signing key; never publish an APK with an ephemeral key."""
    try:
        run = lambda *a: subprocess.run(list(a), capture_output=True, text=True)
        git_dir = os.environ.get("TRUSTED_GIT_DIR")
        workspace = os.environ.get("GITHUB_WORKSPACE", os.getcwd())
        if git_dir:
            git = lambda *a: run("git", "--git-dir", git_dir, "--work-tree", workspace, *a)
        else:
            git = lambda *a: run("git", *a)
        git("config", "user.name", "nexabuild")
        git("config", "user.email", "nexabuild@users.noreply.github.com")
        git("add", enc)
        commit = git("commit", "-q", "-m", "Simpan kunci tetap terenkripsi")
        if commit.returncode:
            fail("Keystore terenkripsi gagal dicatat ke repo build: " + (commit.stderr or commit.stdout).strip())
        helper = "!f() { echo username=x-access-token; echo password=$GH_TOKEN; }; f"
        ref = os.environ.get("GITHUB_REF_NAME", "main")
        pushed = git("-c", "credential.helper=" + helper, "push", "-q", "origin", "HEAD:" + ref)
        if pushed.returncode:
            git("-c", "credential.helper=" + helper, "pull", "--rebase", "-q", "origin", ref)
            pushed = git("-c", "credential.helper=" + helper, "push", "-q", "origin", "HEAD:" + ref)
        if pushed.returncode:
            fail("Keystore terenkripsi gagal disimpan ke repo build. Periksa izin contents:write dan branch protection. Build dihentikan agar APK tidak memakai kunci sementara.")
    except SystemExit:
        raise
    except Exception as e:
        fail("Kunci tetap tidak dapat disimpan ke repo build: %s" % e)


def keystore():
    ks = os.path.abspath("release.jks")
    seed = os.environ.get("KS_SEED", "")
    if os.environ.get("KS_B64"):
        try:
            raw = base64.b64decode(os.environ["KS_B64"], validate=True)
        except Exception:
            fail("Secret KEYSTORE_B64 bukan base64 yang valid.")
        kp = os.environ.get("KS_PASS", "")
        al = os.environ.get("KEY_ALIAS", "")
        if not kp or not al:
            fail("Secret KS_PASS dan KEY_ALIAS wajib diisi bersama KEYSTORE_B64.")
        if not raw:
            fail("Secret KEYSTORE_B64 kosong.")
        open(ks, "wb").write(raw)
        print("Keystore: dari secrets")
    elif seed:
        kp = hashlib.sha256(("nexa-ks:" + seed).encode()).hexdigest()[:24]
        al = "nexa"
        enc = ".nexa/release.jks.enc"
        if os.path.exists(enc):
            r = subprocess.run(["openssl", "enc", "-d", "-aes-256-cbc", "-pbkdf2", "-in", enc, "-out", ks, "-pass", "env:KS_SEED"])
            if r.returncode != 0:
                fail("Kunci tetap tidak bisa dibuka. Secret KS_SEED berubah? Hapus berkas .nexa/release.jks.enc di repo build untuk membuat kunci baru (APK lama tidak bisa diperbarui).")
            print("Keystore: kunci tetap dari repo")
        else:
            if not os.path.exists(ks):
                sh("keytool", "-genkeypair", "-keystore", ks, "-alias", al, "-keyalg", "RSA", "-keysize", "2048",
                   "-validity", "10000", "-storepass", kp, "-keypass", kp, "-dname", "CN=NexaBuild")
            os.makedirs(".nexa", exist_ok=True)
            sh("openssl", "enc", "-aes-256-cbc", "-pbkdf2", "-salt", "-in", ks, "-out", enc, "-pass", "env:KS_SEED")
            persist_key(enc)
            print("Keystore: kunci tetap dibuat dan disimpan terenkripsi")
    else:
        fail("Kunci tanda tangan belum dikonfigurasi. Aktifkan KS_SEED (Kunci tetap otomatis) atau simpan keystore sendiri sebelum build.")
    return ks, kp, al


def clean_vn(v):
    return re.sub(r"[^A-Za-z0-9_.+-]", "", str(v or "")) or "1.0.0"


def clean_out(v):
    return re.sub(r"[^\w.-]", "", str(v or "")).strip(".") or "app"


def ktq(s):
    """Literal string Kotlin yang isinya literal string Java (untuk buildConfigField), tanpa interpolasi $."""
    return json.dumps(json.dumps(s)).replace("$", "\\u0024")


KW = set("abstract actual annotation as assert boolean break byte by case catch char class companion const constructor continue crossinline data default delegate do double dynamic else enum expect extends external false field final finally float for fun get goto if implements import in infix init inline inner instanceof int interface internal is lateinit long native new noinline null object open operator out override package param private property protected public receiver reified return sealed set setparam short static strictfp super suspend switch synchronized tailrec this throw throws transient true try typealias val var vararg void volatile when where while".split())


def safe_pkg(p):
    """Package valid untuk Java/Kotlin: huruf kecil, bukan kata kunci, tidak diawali angka."""
    out = []
    for s in re.sub(r"[^a-z0-9_.]", "", (p or "").lower()).split("."):
        if not s:
            continue
        if s[0].isdigit():
            s = "a" + s
        out.append(s + "_" if s in KW else s)
    r = ".".join(out)
    if r.count(".") < 1:
        r = "com.app." + (out[0] if out else "app")
    if r != p:
        print("::notice::Package name disesuaikan agar valid: %s -> %s" % (p, r))
    return r


def install_cmd(work):
    j = lambda f: os.path.exists(os.path.join(work, f))
    if j("pnpm-lock.yaml"):
        return "corepack enable && pnpm install --no-frozen-lockfile"
    if j("yarn.lock"):
        return "corepack enable && yarn install --non-interactive"
    if j("package-lock.json"):
        return "npm ci --no-audit --no-fund || npm install --no-audit --no-fund"
    return "npm install --no-audit --no-fund"


def process_icon(background="#FFD600", res_root=None, fg_name="ic_fg", bg_name="nexa_icon_bg"):
    """Generate adaptive foreground and legacy density launcher icons from the build repo icon."""
    src_png = os.path.join(os.environ.get("GITHUB_WORKSPACE", os.getcwd()), "assets", "icon.png")
    if not re.fullmatch(r"#[0-9a-fA-F]{6}", str(background or "")):
        background = "#FFD600"
    if not os.path.isfile(src_png):
        return False
    try:
        from PIL import Image, ImageOps, ImageColor
    except ImportError as e:
        print("::warning::Pillow belum tersedia, ikon bawaan dipakai: %s" % e)
        return False
    Image.MAX_IMAGE_PIXELS = None  # ukuran gambar sumber bebas; hasil akhir selalu <= 432 px
    try:
        with Image.open(src_png) as source:
            try:
                source.draft("RGB", (1024, 1024))  # hemat memori untuk gambar sangat besar
            except Exception:
                pass
            source = ImageOps.exif_transpose(source).convert("RGBA")
            if source.width < 16 or source.height < 16:
                print("::warning::Ikon terlalu kecil, ikon bawaan dipakai.")
                return False
            art = ImageOps.contain(source, (288, 288), Image.Resampling.LANCZOS)
            fg = Image.new("RGBA", (432, 432), (0, 0, 0, 0))
            fg.alpha_composite(art, ((432-art.width)//2, (432-art.height)//2))
            res_root = res_root or os.path.join(D, "app/src/main/res")
            fg_dir = os.path.join(res_root, "drawable-nodpi")
            os.makedirs(fg_dir, exist_ok=True)
            fg.save(os.path.join(fg_dir, fg_name + ".png"), format="PNG", optimize=True)

            values_dir = os.path.join(res_root, "values")
            os.makedirs(values_dir, exist_ok=True)
            with open(os.path.join(values_dir, "nexa_icon_colors.xml"), "w") as colors:
                colors.write('<resources><color name="%s">%s</color></resources>\n' % (bg_name, background))
            adaptive_dir = os.path.join(res_root, "mipmap-anydpi-v26")
            os.makedirs(adaptive_dir, exist_ok=True)
            adaptive_xml = (
                '<adaptive-icon xmlns:android="http://schemas.android.com/apk/res/android">\n'
                '    <background android:drawable="@color/%s"/>\n'
                '    <foreground android:drawable="@drawable/%s"/>\n'
                '</adaptive-icon>\n'
            ) % (bg_name, fg_name)
            with open(os.path.join(adaptive_dir, "ic_launcher.xml"), "w") as adaptive:
                adaptive.write(adaptive_xml)

            bg = Image.new("RGBA", (432, 432), ImageColor.getrgb(background) + (255,))
            legacy_art = ImageOps.contain(source, (340, 340), Image.Resampling.LANCZOS)
            bg.alpha_composite(legacy_art, ((432-legacy_art.width)//2, (432-legacy_art.height)//2))
            for density, px in (("mdpi", 48), ("hdpi", 72), ("xhdpi", 96),
                                ("xxhdpi", 144), ("xxxhdpi", 192)):
                folder = os.path.join(res_root, "mipmap-" + density)
                os.makedirs(folder, exist_ok=True)
                bg.resize((px, px), Image.Resampling.LANCZOS).save(
                    os.path.join(folder, "ic_launcher.png"), format="PNG", optimize=True)
        vector = os.path.join(res_root, "drawable", fg_name + ".xml")
        if os.path.exists(vector):
            os.remove(vector)
        return True
    except SystemExit:
        raise
    except Exception as e:
        print("::warning::Ikon kustom tidak bisa diproses, ikon bawaan dipakai: %s" % e)
        return False
