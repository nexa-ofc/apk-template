"""Pembuat MainActivity.kt. Fitur opsional hanya disertakan bila dipilih, supaya build bawaan tetap sederhana."""

BASE = '''package @PKG@

import android.app.Activity
import android.content.Intent
import android.graphics.Color
import android.net.Uri
import android.os.Bundle
import android.view.View
import android.view.WindowManager
import android.webkit.WebResourceError
import android.webkit.WebResourceRequest
import android.webkit.WebResourceResponse
import android.webkit.WebView
import android.webkit.WebViewClient
import android.widget.TextView
import androidx.swiperefreshlayout.widget.SwipeRefreshLayout
import androidx.core.view.ViewCompat
import androidx.core.view.WindowCompat
import androidx.core.view.WindowInsetsCompat
import androidx.webkit.WebViewAssetLoader
@IMPORTS@
class MainActivity : Activity() {
    private var web: WebView? = null
    private var swipe: SwipeRefreshLayout? = null
@FIELDS@
    override fun onCreate(savedInstanceState: Bundle?) {
        super.onCreate(savedInstanceState)
@PRE@
        if (BuildConfig.STATUS_COLOR.isNotEmpty()) window.statusBarColor = Color.parseColor(BuildConfig.STATUS_COLOR)
        var rootView: View? = null
        if (BuildConfig.APP_URL.isNotEmpty()) {
            val loader = WebViewAssetLoader.Builder()
                .addPathHandler("/", WebViewAssetLoader.AssetsPathHandler(this)).build()
            val w = WebView(this)
            w.settings.javaScriptEnabled = true
            w.settings.domStorageEnabled = true
            w.settings.allowFileAccess = false
            w.settings.allowContentAccess = true
            w.settings.allowFileAccessFromFileURLs = false
            w.settings.allowUniversalAccessFromFileURLs = false
            w.settings.mixedContentMode = android.webkit.WebSettings.@MIXED@
            w.settings.safeBrowsingEnabled = true
            w.settings.setSupportZoom(BuildConfig.ZOOM)
            w.settings.builtInZoomControls = BuildConfig.ZOOM
            w.settings.displayZoomControls = false
            if (BuildConfig.USER_AGENT.isNotEmpty()) w.settings.userAgentString = BuildConfig.USER_AGENT
@WEBSET@
            w.webViewClient = object : WebViewClient() {
                override fun shouldInterceptRequest(view: WebView, request: WebResourceRequest): WebResourceResponse? =
                    loader.shouldInterceptRequest(request.url)

                override fun shouldOverrideUrlLoading(view: WebView, request: WebResourceRequest): Boolean {
                    val u = request.url
                    val s = u.scheme ?: ""
                    if (s == "file" || s == "data" || s == "javascript") return true
                    if (s != "http" && s != "https" && s != "about" && s != "blob") {
                        try {
                            startActivity(Intent(Intent.ACTION_VIEW, u))
                        } catch (e: Exception) {
                        }
                        return true
                    }
                    val internal = u.host == "appassets.androidplatform.net" || u.host == Uri.parse(BuildConfig.APP_URL).host
                    if (BuildConfig.EXTERNAL && !internal) {
                        startActivity(Intent(Intent.ACTION_VIEW, u))
                        return true
                    }
                    return false
                }

                override fun onReceivedError(view: WebView, request: WebResourceRequest, error: WebResourceError) {
                    swipe?.isRefreshing = false
                    if (BuildConfig.OFFLINE && request.isForMainFrame) view.loadUrl("https://appassets.androidplatform.net/__offline.html")
                }

                override fun onPageFinished(view: WebView, url: String) {
                    swipe?.isRefreshing = false
                }
            }
            web = w
            if (BuildConfig.PTR) {
                val sr = SwipeRefreshLayout(this)
                sr.addView(w)
                sr.setOnRefreshListener { w.reload() }
                swipe = sr
                setContentView(sr)
                rootView = sr
            } else {
                setContentView(w)
                rootView = w
            }
            w.loadUrl(BuildConfig.APP_URL)
        } else {
            val t = TextView(this)
            t.text = getString(R.string.app_name)
            t.textSize = 24f
            t.setPadding(48, 96, 48, 48)
            setContentView(t)
            rootView = t
        }
        WindowCompat.setDecorFitsSystemWindows(window, false)
        rootView?.let { root ->
            ViewCompat.setOnApplyWindowInsetsListener(root) { view, insets ->
                val bars = insets.getInsets(WindowInsetsCompat.Type.systemBars())
                if (BuildConfig.KIOSK || BuildConfig.FULLSCREEN) {
                    view.setPadding(0, 0, 0, 0)
                } else {
                    view.setPadding(bars.left, bars.top, bars.right, bars.bottom)
                }
                insets
            }
            ViewCompat.requestApplyInsets(root)
        }
        if (BuildConfig.KIOSK || BuildConfig.KEEP_ON) window.addFlags(WindowManager.LayoutParams.FLAG_KEEP_SCREEN_ON)
        if (BuildConfig.KIOSK || BuildConfig.FULLSCREEN) {
            window.decorView.systemUiVisibility = View.SYSTEM_UI_FLAG_FULLSCREEN or View.SYSTEM_UI_FLAG_HIDE_NAVIGATION or View.SYSTEM_UI_FLAG_IMMERSIVE_STICKY
        }
@POST@
    }
@METHODS@
}
'''

CHROME = '''            w.webChromeClient = object : WebChromeClient() {
                override fun onShowFileChooser(view: WebView, callback: ValueCallback<Array<Uri>>, params: WebChromeClient.FileChooserParams): Boolean {
                    fileCb?.onReceiveValue(null)
                    fileCb = callback
                    val i = Intent(Intent.ACTION_GET_CONTENT)
                    i.addCategory(Intent.CATEGORY_OPENABLE)
                    i.type = "*/*"
                    i.putExtra(Intent.EXTRA_ALLOW_MULTIPLE, params.mode == WebChromeClient.FileChooserParams.MODE_OPEN_MULTIPLE)
                    try {
                        startActivityForResult(i, 4711)
                    } catch (e: Exception) {
                        fileCb = null
                        return false
                    }
                    return true
                }

                override fun onPermissionRequest(request: PermissionRequest) {
                    runOnUiThread {
                        val appUri = Uri.parse(BuildConfig.APP_URL)
                        val appOrigin = "${appUri.scheme}://${appUri.host}${if (appUri.port != -1) ":${appUri.port}" else ""}"
                        if (request.origin.toString().trimEnd('/') != appOrigin) {
                            request.deny()
                        } else {
                            val allowed = request.resources.filter { resource ->
                                (resource == PermissionRequest.RESOURCE_VIDEO_CAPTURE &&
                                    checkSelfPermission(android.Manifest.permission.CAMERA) == android.content.pm.PackageManager.PERMISSION_GRANTED) ||
                                (resource == PermissionRequest.RESOURCE_AUDIO_CAPTURE &&
                                    checkSelfPermission(android.Manifest.permission.RECORD_AUDIO) == android.content.pm.PackageManager.PERMISSION_GRANTED)
                            }
                            if (allowed.isEmpty()) request.deny() else request.grant(allowed.toTypedArray())
                        }
                    }
                }

                override fun onGeolocationPermissionsShowPrompt(origin: String, callback: GeolocationPermissions.Callback) {
                    val appUri = Uri.parse(BuildConfig.APP_URL)
                    val appOrigin = "${appUri.scheme}://${appUri.host}${if (appUri.port != -1) ":${appUri.port}" else ""}"
                    val granted = origin.trimEnd('/') == appOrigin &&
                        checkSelfPermission(android.Manifest.permission.ACCESS_FINE_LOCATION) == android.content.pm.PackageManager.PERMISSION_GRANTED
                    callback.invoke(origin, granted, false)
                }
            }
'''
CHROME_METHODS = '''
    override fun onActivityResult(requestCode: Int, resultCode: Int, data: Intent?) {
        if (requestCode == 4711) {
            var result: Array<Uri>? = null
            if (resultCode == RESULT_OK && data != null) {
                val clip = data.clipData
                val single = data.data
                if (clip != null) {
                    result = Array(clip.itemCount) { clip.getItemAt(it).uri }
                } else if (single != null) {
                    result = arrayOf(single)
                }
            }
            fileCb?.onReceiveValue(result)
            fileCb = null
        } else {
            super.onActivityResult(requestCode, resultCode, data)
        }
    }
'''
DOWNLOAD = '''            w.setDownloadListener { url, userAgent, contentDisposition, mimetype, _ ->
                try {
                    val r = DownloadManager.Request(Uri.parse(url))
                    r.setMimeType(mimetype)
                    r.addRequestHeader("User-Agent", userAgent)
                    r.setNotificationVisibility(DownloadManager.Request.VISIBILITY_VISIBLE_NOTIFY_COMPLETED)
                    r.setDestinationInExternalPublicDir(Environment.DIRECTORY_DOWNLOADS, URLUtil.guessFileName(url, contentDisposition, mimetype))
                    (getSystemService(DOWNLOAD_SERVICE) as DownloadManager).enqueue(r)
                    Toast.makeText(this, "Mengunduh berkas...", Toast.LENGTH_SHORT).show()
                } catch (e: Exception) {
                    try {
                        startActivity(Intent(Intent.ACTION_VIEW, Uri.parse(url)))
                    } catch (x: Exception) {
                    }
                }
            }
'''


def ask_method(want):
    lines = []
    if "camera" in want:
        lines.append("        want.add(Manifest.permission.CAMERA)")
    if "microphone" in want:
        lines.append("        want.add(Manifest.permission.RECORD_AUDIO)")
    if "media" in want:
        lines.append('        if (android.os.Build.VERSION.SDK_INT >= 33) { want.add("android.permission.READ_MEDIA_IMAGES"); want.add("android.permission.READ_MEDIA_VIDEO"); want.add("android.permission.READ_MEDIA_AUDIO") }')
    if "bluetooth" in want:
        lines.append('        if (android.os.Build.VERSION.SDK_INT >= 31) { want.add("android.permission.BLUETOOTH_CONNECT"); want.add("android.permission.BLUETOOTH_SCAN") }')
    if "nearby" in want:
        lines.append('        if (android.os.Build.VERSION.SDK_INT >= 33) want.add("android.permission.NEARBY_WIFI_DEVICES")')
    if "contacts" in want:
        lines.append("        want.add(Manifest.permission.READ_CONTACTS)")
    if "calendar" in want:
        lines.append("        want.add(Manifest.permission.READ_CALENDAR)")
        lines.append("        want.add(Manifest.permission.WRITE_CALENDAR)")
    if "phone" in want:
        lines.append("        want.add(Manifest.permission.CALL_PHONE)")
    if "location" in want:
        lines.append("        want.add(Manifest.permission.ACCESS_FINE_LOCATION)")
        lines.append("        want.add(Manifest.permission.ACCESS_COARSE_LOCATION)")
    if "notifications" in want:
        lines.append('        if (android.os.Build.VERSION.SDK_INT >= 33) want.add("android.permission.POST_NOTIFICATIONS")')
    if "storage" in want:
        lines.append("        if (android.os.Build.VERSION.SDK_INT < 33) want.add(Manifest.permission.READ_EXTERNAL_STORAGE)")
    if "download" in want:
        lines.append("        if (android.os.Build.VERSION.SDK_INT < 29) want.add(Manifest.permission.WRITE_EXTERNAL_STORAGE)")
    return '''
    private fun askPermissions() {
        val want = ArrayList<String>()
''' + "\n".join(lines) + '''
        val need = want.filter { checkSelfPermission(it) != PackageManager.PERMISSION_GRANTED }
        if (need.isNotEmpty()) requestPermissions(need.toTypedArray(), 4712)
    }
'''


def activity_source(pkg, c, perms):
    imports, fields, pre, webset, post, methods = set(), [], [], [], [], []
    chrome = bool(c.get("upl")) or "camera" in perms or "location" in perms or "microphone" in perms
    compat = c.get("compat", True) is not False
    dwn = bool(c.get("dwn"))
    dbl = bool(c.get("dbl"))
    if c.get("sec"):
        pre.append("        window.setFlags(WindowManager.LayoutParams.FLAG_SECURE, WindowManager.LayoutParams.FLAG_SECURE)")
    if chrome:
        imports |= {"android.webkit.WebChromeClient", "android.webkit.PermissionRequest", "android.webkit.GeolocationPermissions", "android.webkit.ValueCallback"}
        fields.append("    private var fileCb: ValueCallback<Array<Uri>>? = null")
        webset.append(CHROME)
        methods.append(CHROME_METHODS)
    if dwn:
        imports |= {"android.app.DownloadManager", "android.os.Environment", "android.webkit.URLUtil", "android.widget.Toast"}
        webset.append(DOWNLOAD)
    if compat:
        webset.append("            w.settings.mediaPlaybackRequiresUserGesture = false\n"
                      "            w.settings.databaseEnabled = true\n"
                      "            android.webkit.CookieManager.getInstance().setAcceptThirdPartyCookies(w, true)\n")
    want = [p for p in ("camera", "microphone", "location", "notifications", "storage", "media",
                        "bluetooth", "nearby", "contacts", "calendar", "phone") if p in perms]
    if dwn:
        want.append("download")
    if want and c.get("rp", True):
        imports |= {"android.Manifest", "android.content.pm.PackageManager"}
        post.append("        askPermissions()")
        methods.append(ask_method(want))
    if dbl:
        imports.add("android.widget.Toast")
        fields.append("    private var lastBack = 0L")
        methods.append('''
    override fun onBackPressed() {
        val w = web
        if (w != null && w.canGoBack()) {
            w.goBack()
            return
        }
        val now = System.currentTimeMillis()
        if (now - lastBack < 2000) {
            super.onBackPressed()
        } else {
            lastBack = now
            Toast.makeText(this, "Tekan sekali lagi untuk keluar", Toast.LENGTH_SHORT).show()
        }
    }
''')
    else:
        methods.append('''
    override fun onBackPressed() {
        val w = web
        if (w != null && w.canGoBack()) w.goBack() else super.onBackPressed()
    }
''')
    s = BASE
    for k, v in (("@IMPORTS@", "".join("import %s\n" % i for i in sorted(imports))), ("@FIELDS@", "\n".join(fields) + ("\n" if fields else "")),
                 ("@PRE@", "\n".join(pre) + ("\n" if pre else "")), ("@WEBSET@", "".join(webset)),
                 ("@POST@", "\n".join(post) + ("\n" if post else "")), ("@METHODS@", "".join(methods))):
        s = s.replace(k, v)
    s = s.replace("@MIXED@", "MIXED_CONTENT_COMPATIBILITY_MODE" if compat else "MIXED_CONTENT_NEVER_ALLOW")
    return s.replace("@PKG@", pkg)
