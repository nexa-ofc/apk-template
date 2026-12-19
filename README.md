# apk-template — workflow pembuat APK/AAB

Repo ini berisi workflow GitHub Actions yang dipakai NexaBuild. Jenis proyek dikenali otomatis: Web (HTML/Vite/React/Vue), Gradle Android, Flutter, Capacitor, React Native/Expo, atau proyek dasar dari nol.

## Cara pakai
1. Buat repo `apk-template`, unggah seluruh isi folder ini.
2. **Settings → centang "Template repository"** (opsional; kalau tidak, NexaBuild menyalin isinya otomatis).
3. Di dashboard NexaBuild, isi Pengaturan lanjutan: template = `USERNAME/apk-template`. Repo boleh public.

## Isi
- `.github/workflows/build.yml` — validate → build → sign (job terpisah), retry otomatis, rilis ke GitHub Release.
- `tools/nexa/*.py` — deteksi proyek, patch Gradle, pembuat proyek dasar, ikon (ukuran sumber bebas), penandatanganan dan audit hasil.

## Menambah workflow lain
Salin `build.yml` ke nama baru (mis. `build-flutter.yml`), ubah sesuai kebutuhan, lalu pilih nama file itu di dashboard (Pengaturan lanjutan → File workflow). Aktifkan "Pakai workflow template apa adanya" agar tidak ditimpa.
