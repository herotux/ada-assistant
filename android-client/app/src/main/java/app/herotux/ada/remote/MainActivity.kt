package app.herotux.ada.remote

import android.app.Activity
import android.app.AlertDialog
import android.content.ClipData
import android.content.ClipboardManager
import android.content.Context
import android.content.Intent
import android.content.pm.PackageManager
import android.graphics.Color
import android.net.nsd.NsdManager
import android.net.nsd.NsdServiceInfo
import android.os.Build
import android.os.Bundle
import android.view.Gravity
import android.view.View
import android.webkit.*
import android.widget.Button
import android.widget.EditText
import android.widget.FrameLayout
import android.widget.LinearLayout
import android.widget.ProgressBar
import android.widget.ScrollView
import android.widget.TextView
import java.io.File
import java.net.Inet4Address
import java.net.InetAddress
import java.text.SimpleDateFormat
import java.util.Date
import java.util.Locale

class MainActivity : Activity() {
    private lateinit var nsd: NsdManager
    private lateinit var root: LinearLayout
    private lateinit var status: TextView
    private lateinit var detail: TextView
    private lateinit var progress: ProgressBar
    private lateinit var retry: Button
    private lateinit var report: Button
    private lateinit var manualAddress: EditText
    private lateinit var manualConnect: Button
    private lateinit var webContainer: FrameLayout
    private lateinit var sourceButton: Button
    private var web: WebView? = null
    private var phoneMicStreamer: PhoneMicStreamer? = null

    private var discoveryListener: NsdManager.DiscoveryListener? = null
    private var discovering = false
    private var resolving = false
    private var dashboardUrl: String? = null
    private var dashboardHost: String? = null
    private var resumed = false
    private val diagnostics = ArrayDeque<String>()

    override fun onCreate(savedInstanceState: Bundle?) {
        installCrashHandler()
        super.onCreate(savedInstanceState)
        nsd = getSystemService(NSD_SERVICE) as NsdManager
        addLog("برنامه اجرا شد؛ نسخه ${BuildConfig.VERSION_NAME}")
        buildUi()
    }

    private fun installCrashHandler() {
        val previous = Thread.getDefaultUncaughtExceptionHandler()
        Thread.setDefaultUncaughtExceptionHandler { thread, error ->
            try {
                val stamp = SimpleDateFormat("yyyy-MM-dd HH:mm:ss", Locale.US).format(Date())
                val reportText = buildString {
                    appendLine("ADA Android crash report")
                    appendLine("Time: $stamp")
                    appendLine("Thread: ${thread.name}")
                    appendLine("Android: ${Build.VERSION.RELEASE} (API ${Build.VERSION.SDK_INT})")
                    appendLine("Device: ${Build.MANUFACTURER} ${Build.MODEL}")
                    appendLine("App version: ${BuildConfig.VERSION_NAME}")
                    appendLine()
                    appendLine("Exception:")
                    appendLine(error.stackTraceToString())
                }
                File(filesDir, CRASH_FILE).writeText(reportText, Charsets.UTF_8)
                getSharedPreferences(PREFS, MODE_PRIVATE).edit()
                    .putString(KEY_LAST_CRASH, reportText).apply()
            } catch (_: Throwable) {
            }
            if (previous != null) previous.uncaughtException(thread, error)
            else {
                android.os.Process.killProcess(android.os.Process.myPid())
                kotlin.system.exitProcess(10)
            }
        }
    }

    private fun addLog(message: String) {
        val stamp = SimpleDateFormat("HH:mm:ss", Locale.US).format(Date())
        diagnostics.addLast("$stamp  $message")
        while (diagnostics.size > 80) diagnostics.removeFirst()
        getSharedPreferences(PREFS, MODE_PRIVATE).edit()
            .putString(KEY_DIAGNOSTICS, diagnostics.joinToString("\n")).apply()
    }

    private fun buildUi() {
        root = LinearLayout(this).apply {
            orientation = LinearLayout.VERTICAL
            gravity = Gravity.CENTER_HORIZONTAL
            setPadding(dp(18), dp(20), dp(18), dp(14))
            setBackgroundColor(Color.rgb(9, 14, 27))
        }
        val title = TextView(this).apply {
            text = "آدا"
            textSize = 29f
            setTextColor(Color.rgb(94, 234, 212))
            gravity = Gravity.CENTER
        }
        status = TextView(this).apply {
            text = "در حال آماده‌سازی…"
            textSize = 17f
            setTextColor(Color.WHITE)
            gravity = Gravity.CENTER
        }
        detail = TextView(this).apply {
            text = "گوشی و رزبری‌پای باید به یک شبکهٔ Wi-Fi متصل باشند."
            textSize = 13f
            setTextColor(Color.rgb(160, 174, 195))
            gravity = Gravity.CENTER
        }
        progress = ProgressBar(this)
        retry = Button(this).apply {
            text = "اتصال دوباره"
            setOnClickListener { retryConnection() }
        }
        report = Button(this).apply {
            text = "گزارش خرابی و عیب‌یابی"
            setOnClickListener { showDiagnostics() }
        }
        val manualLabel = TextView(this).apply {
            text = "اتصال مستقیم به رزبری‌پای"
            textSize = 14f
            setTextColor(Color.rgb(94, 234, 212))
            gravity = Gravity.START or Gravity.CENTER_VERTICAL
        }
        manualAddress = EditText(this).apply {
            hint = "مثلاً 10.21.179.91:8765"
            textSize = 16f
            setSingleLine(true)
            inputType = android.text.InputType.TYPE_CLASS_TEXT or android.text.InputType.TYPE_TEXT_VARIATION_URI
            textDirection = View.TEXT_DIRECTION_LTR
            gravity = Gravity.CENTER_VERTICAL or Gravity.START
            setTextColor(Color.WHITE)
            setHintTextColor(Color.rgb(180, 190, 208))
            setText(getSharedPreferences(PREFS, MODE_PRIVATE).getString(KEY_SERVER_ADDRESS, "").orEmpty())
            setPadding(dp(14), dp(8), dp(14), dp(8))
            setBackgroundColor(Color.rgb(28, 39, 59))
        }
        manualConnect = Button(this).apply {
            text = "اتصال با آدرس واردشده"
            isAllCaps = false
            setOnClickListener { connectToManualAddress() }
        }
        webContainer = FrameLayout(this).apply { visibility = View.GONE }
        sourceButton = Button(this).apply {
            text = "ورودی: میکروفون رزبری"
            isAllCaps = false
            visibility = View.GONE
            setOnClickListener { toggleMicrophoneSource() }
        }
        webContainer.addView(sourceButton, FrameLayout.LayoutParams(
            FrameLayout.LayoutParams.WRAP_CONTENT, dp(48), Gravity.TOP or Gravity.END
        ).apply { topMargin = dp(10); marginEnd = dp(10) })

        root.addView(title, LinearLayout.LayoutParams(-1, dp(52)))
        root.addView(status, LinearLayout.LayoutParams(-1, dp(48)))
        root.addView(detail, LinearLayout.LayoutParams(-1, dp(54)))
        root.addView(manualLabel, LinearLayout.LayoutParams(-1, dp(30)))
        root.addView(manualAddress, LinearLayout.LayoutParams(-1, dp(54)))
        root.addView(manualConnect, LinearLayout.LayoutParams(-1, dp(50)))
        root.addView(progress, LinearLayout.LayoutParams(dp(40), dp(40)))
        root.addView(retry, LinearLayout.LayoutParams(-1, dp(48)))
        root.addView(report, LinearLayout.LayoutParams(-1, dp(48)))
        root.addView(webContainer, LinearLayout.LayoutParams(-1, 0, 1f))
        setContentView(root)
        addLog("رابط کاربری ساخته شد")
    }

    private fun createWebView(): WebView {
        return WebView(this).also { view ->
            view.addJavascriptInterface(AdaConfigBridge(this), "ADAConfig")
            view.settings.javaScriptEnabled = true
            view.settings.domStorageEnabled = true
            view.settings.loadsImagesAutomatically = true
            view.settings.mixedContentMode = WebSettings.MIXED_CONTENT_NEVER_ALLOW
            view.webViewClient = object : WebViewClient() {
                override fun shouldOverrideUrlLoading(view: WebView, request: WebResourceRequest): Boolean {
                    val uri = request.url
                    val allowedHost = dashboardHost
                    if ((uri.scheme == "http" || uri.scheme == "https") && uri.host == allowedHost) return false
                    if (uri.scheme == "http" || uri.scheme == "https") {
                        try {
                            startActivity(Intent(Intent.ACTION_VIEW, uri))
                        } catch (error: Exception) {
                            addLog("بازکردن لینک خارجی ناموفق: ${error.javaClass.simpleName}: ${error.message}")
                            showError("امکان بازکردن لینک خارجی وجود ندارد.")
                        }
                        return true
                    }
                    return true
                }

                override fun onPageStarted(view: WebView, url: String, favicon: android.graphics.Bitmap?) {
                    addLog("شروع بارگذاری داشبورد: $url")
                    status.text = "در حال باز کردن داشبورد آدا…"
                    progress.visibility = View.VISIBLE
                }

                override fun onPageFinished(view: WebView, url: String) {
                    addLog("داشبورد بارگذاری شد")
                    status.text = "به دستیار آدا متصل شدی"
                    detail.text = "داشبورد آماده استفاده است."
                    progress.visibility = View.GONE
                    retry.visibility = View.GONE
                    sourceButton.visibility = View.VISIBLE
                }

                override fun onReceivedError(view: WebView, request: WebResourceRequest, error: WebResourceError) {
                    if (request.isForMainFrame) {
                        val message = "WebView error ${error.errorCode}: ${error.description}"
                        addLog(message)
                        showError("داشبورد باز نشد: ${error.description}")
                    }
                }

                override fun onReceivedHttpError(view: WebView, request: WebResourceRequest, response: WebResourceResponse) {
                    if (request.isForMainFrame) addLog("HTTP ${response.statusCode} هنگام بارگذاری داشبورد")
                }

                override fun onRenderProcessGone(view: WebView, detail: RenderProcessGoneDetail): Boolean {
                    addLog("WebView renderer متوقف شد؛ crashed=${detail.didCrash()}, priority=${detail.rendererPriorityAtExit()}")
                    if (web === view) {
                        webContainer.removeView(view)
                        web = null
                    }
                    try { view.destroy() } catch (_: Exception) {}
                    showError("موتور نمایش صفحه متوقف شد. برنامه باز می‌ماند؛ اتصال دوباره را بزن.")
                    return true
                }
            }
            view.webChromeClient = WebChromeClient()
        }
    }

    private fun openDashboard(url: String) {
        if (android.os.Looper.myLooper() != android.os.Looper.getMainLooper()) {
            runOnUiThread { openDashboard(url) }
            return
        }
        try {
            if (web == null) {
                val fresh = createWebView()
                web = fresh
                webContainer.removeAllViews()
                webContainer.addView(fresh, FrameLayout.LayoutParams(-1, -1))
                webContainer.addView(sourceButton, FrameLayout.LayoutParams(
                    FrameLayout.LayoutParams.WRAP_CONTENT, dp(48), Gravity.TOP or Gravity.END
                ).apply { topMargin = dp(10); marginEnd = dp(10) })
            }
            progress.visibility = View.VISIBLE
            retry.visibility = View.VISIBLE
            webContainer.visibility = View.VISIBLE
            web?.loadUrl(url)
        } catch (error: Throwable) {
            addLog("خطا در ساخت/بازکردن WebView: ${error.stackTraceToString()}")
            showError("خطا در بازکردن صفحه: ${error.javaClass.simpleName}")
        }
    }

    private fun connectToManualAddress() {
        val raw = manualAddress.text.toString().trim()
        val value = raw.removePrefix("http://").removePrefix("https://").trimEnd('/')
        val match = Regex("^([A-Za-z0-9._-]+)(?::([0-9]{1,5}))?$").matchEntire(value)
        if (match == null) {
            showError("آدرس معتبر نیست. نمونه: 10.21.179.91:8765")
            return
        }
        val host = match.groupValues[1]
        val port = match.groupValues[2].takeIf { it.isNotBlank() }?.toIntOrNull() ?: 8765
        if (port !in 1..65535) {
            showError("شماره پورت باید بین 1 تا 65535 باشد.")
            return
        }
        getSharedPreferences(PREFS, MODE_PRIVATE).edit()
            .putString(KEY_SERVER_ADDRESS, "$host:$port").apply()
        stopDiscovery()
        dashboardHost = host
        dashboardUrl = "http://$host:$port/"
        addLog("اتصال دستی انتخاب شد: $dashboardUrl")
        status.text = "در حال اتصال به رزبری‌پای…"
        detail.text = "$host · پورت $port"
        openDashboard(dashboardUrl!!)
    }

    private fun retryConnection() {
        addLog("کاربر اتصال دوباره را درخواست کرد")
        val url = dashboardUrl
        if (url != null) {
            if (web == null) openDashboard(url) else {
                progress.visibility = View.VISIBLE
                web?.reload()
            }
        } else {
            showDiscovery()
            startDiscovery()
        }
    }

    override fun onResume() {
        super.onResume()
        resumed = true
        if (dashboardUrl == null) startDiscovery()
    }

    override fun onPause() {
        resumed = false
        stopDiscovery()
        super.onPause()
    }

    override fun onStop() {
        stopPhoneMicrophone()
        super.onStop()
    }

    override fun onDestroy() {
        stopPhoneMicrophone()
        stopDiscovery()
        web?.let {
            webContainer.removeView(it)
            it.stopLoading()
            it.destroy()
        }
        web = null
        super.onDestroy()
    }

    private fun toggleMicrophoneSource() {
        if (phoneMicStreamer?.isRunning() == true) {
            stopPhoneMicrophone()
            return
        }
        if (checkSelfPermission(android.Manifest.permission.RECORD_AUDIO) != PackageManager.PERMISSION_GRANTED) {
            requestPermissions(arrayOf(android.Manifest.permission.RECORD_AUDIO), REQUEST_RECORD_AUDIO)
            return
        }
        startPhoneMicrophone()
    }

    private fun startPhoneMicrophone() {
        val host = dashboardHost
        if (host.isNullOrBlank()) {
            showError("ابتدا به رزبری‌پای متصل شو.")
            return
        }
        val password = AdaConfigBridge(this).loadPassword()
        if (password.isBlank()) {
            showError("ابتدا با رمز داشبورد وارد شو؛ سپس میکروفون گوشی را فعال کن.")
            return
        }
        val streamer = PhoneMicStreamer { message ->
            runOnUiThread {
                addLog(message)
                detail.text = message
                sourceButton.text = if (phoneMicStreamer?.isRunning() == true)
                    "ورودی: میکروفون گوشی" else "ورودی: میکروفون رزبری"
            }
        }
        phoneMicStreamer = streamer
        sourceButton.text = "در حال اتصال میکروفون گوشی…"
        streamer.start(host, password)
        sourceButton.postDelayed({
            sourceButton.text = if (streamer.isRunning())
                "ورودی: میکروفون گوشی" else "ورودی: میکروفون رزبری"
        }, 700)
        addLog("درخواست فعال‌سازی میکروفون گوشی")
    }

    private fun stopPhoneMicrophone() {
        phoneMicStreamer?.stop()
        phoneMicStreamer = null
        if (::sourceButton.isInitialized) sourceButton.text = "ورودی: میکروفون رزبری"
    }

    override fun onRequestPermissionsResult(
        requestCode: Int, permissions: Array<out String>, grantResults: IntArray
    ) {
        super.onRequestPermissionsResult(requestCode, permissions, grantResults)
        if (requestCode == REQUEST_RECORD_AUDIO) {
            if (grantResults.isNotEmpty() && grantResults[0] == PackageManager.PERMISSION_GRANTED) {
                startPhoneMicrophone()
            } else {
                showError("برای استفاده از میکروفون گوشی، مجوز ضبط صدا لازم است.")
            }
        }
    }

    private fun startDiscovery() {
        if (!resumed || discovering || dashboardUrl != null) return
        resolving = false
        showDiscovery()
        addLog("جست‌وجوی سرویس شبکه شروع شد")
        val listener = object : NsdManager.DiscoveryListener {
            override fun onDiscoveryStarted(serviceType: String) {
                discovering = true
                status.text = "در حال پیدا کردن رزبری‌پای…"
                addLog("کشف سرویس شروع شد")
            }

            override fun onServiceFound(service: NsdServiceInfo) {
                addLog("سرویس شبکه دیده شد: name=${service.serviceName}, type=${service.serviceType}")
                if (!service.serviceType.trimEnd('.').equals(SERVICE_TYPE.trimEnd('.'), true)) {
                    addLog("نادیده گرفته شد؛ نوع سرویس با HTTP فرق دارد")
                    return
                }
                if (!service.serviceName.contains("ADA Dashboard", ignoreCase = true)) {
                    addLog("نادیده گرفته شد؛ نام سرویس ADA Dashboard نیست")
                    return
                }
                if (resolving || dashboardUrl != null) return
                resolving = true
                status.text = "سرویس آدا پیدا شد؛ در حال اتصال…"
                addLog("سرویس پیدا شد: ${service.serviceName}")
                try {
                    @Suppress("DEPRECATION")
                    nsd.resolveService(service, object : NsdManager.ResolveListener {
                        override fun onResolveFailed(info: NsdServiceInfo, errorCode: Int) {
                            resolving = false
                            addLog("Resolve ناموفق؛ کد خطا: $errorCode")
                            showError("دریافت نشانی آدا ناموفق بود؛ دوباره تلاش کن.")
                        }

                        override fun onServiceResolved(info: NsdServiceInfo) {
                            val address = chooseAddress(info.host)
                            if (address == null || info.port <= 0) {
                                resolving = false
                                addLog("نشانی سرویس نامعتبر بود")
                                showError("آدرس معتبر برای داشبورد دریافت نشد.")
                                return
                            }
                            val host = if (address is Inet4Address) address.hostAddress
                                else "[${address.hostAddress}]"
                            dashboardHost = address.hostAddress
                            dashboardUrl = "http://$host:${info.port}/"
                            addLog("سرویس resolve شد: $dashboardUrl")
                            val resolvedUrl = dashboardUrl!!
                            addLog("تحویل اتصال به نخ اصلی رابط کاربری")
                            runOnUiThread {
                                status.text = "آدا پیدا شد؛ در حال بازکردن داشبورد…"
                                detail.text = "${info.serviceName} · ${info.port}"
                                stopDiscovery()
                                openDashboard(resolvedUrl)
                            }
                        }
                    })
                } catch (error: Exception) {
                    resolving = false
                    addLog("استثنا در resolve: ${error.javaClass.simpleName}: ${error.message}")
                    showError("خطا در دریافت نشانی سرویس.")
                }
            }

            override fun onServiceLost(service: NsdServiceInfo) {
                if (dashboardUrl == null) {
                    detail.text = "سرویس از شبکه خارج شد؛ در حال جست‌وجو…"
                    addLog("سرویس از شبکه خارج شد")
                }
            }

            override fun onDiscoveryStopped(serviceType: String) {
                discovering = false
                addLog("کشف سرویس متوقف شد")
            }

            override fun onStartDiscoveryFailed(serviceType: String, errorCode: Int) {
                discovering = false
                try { nsd.stopServiceDiscovery(this) } catch (_: Exception) {}
                addLog("شروع کشف ناموفق؛ کد خطا: $errorCode")
                showError("شروع جست‌وجو ناموفق بود؛ Wi-Fi را بررسی کن.")
            }

            override fun onStopDiscoveryFailed(serviceType: String, errorCode: Int) {
                addLog("توقف کشف ناموفق؛ کد خطا: $errorCode")
                try { nsd.stopServiceDiscovery(this) } catch (_: Exception) {}
                discovering = false
            }
        }
        discoveryListener = listener
        try {
            nsd.discoverServices(SERVICE_TYPE, NsdManager.PROTOCOL_DNS_SD, listener)
        } catch (error: Exception) {
            discovering = false
            addLog("استثنا در discoverServices: ${error.javaClass.simpleName}: ${error.message}")
            showError("امکان جست‌وجوی شبکه وجود ندارد.")
        }
    }

    private fun chooseAddress(host: InetAddress?): InetAddress? {
        if (host == null || host.isLoopbackAddress || host.isLinkLocalAddress) return null
        return host
    }

    private fun showDiscovery() {
        status.text = "در حال جست‌وجوی دستیار آدا…"
        detail.text = "گوشی و رزبری‌پای باید به یک شبکهٔ Wi-Fi متصل باشند."
        progress.visibility = View.VISIBLE
        retry.visibility = View.VISIBLE
        webContainer.visibility = View.GONE
    }

    private fun showError(message: String) {
        runOnUiThread {
            status.text = "اتصال کامل نشد"
            detail.text = message
            progress.visibility = View.GONE
            retry.visibility = View.VISIBLE
            report.visibility = View.VISIBLE
        }
    }

    private fun stopDiscovery() {
        val listener = discoveryListener ?: return
        discoveryListener = null
        if (discovering) {
            try { nsd.stopServiceDiscovery(listener) }
            catch (error: Exception) { addLog("خطا در توقف کشف: ${error.message}") }
        }
        discovering = false
    }

    private fun showDiagnostics() {
        val prefs = getSharedPreferences(PREFS, MODE_PRIVATE)
        val lastCrash = prefs.getString(KEY_LAST_CRASH, null)
        val savedLogs = prefs.getString(KEY_DIAGNOSTICS, "").orEmpty()
        val crashFile = File(filesDir, CRASH_FILE)
        val crashText = lastCrash ?: if (crashFile.exists()) crashFile.readText() else null
        val text = buildString {
            appendLine("گزارش عیب‌یابی دستیار آدا")
            appendLine("نسخه برنامه: ${BuildConfig.VERSION_NAME}")
            appendLine("اندروید: ${Build.VERSION.RELEASE} (API ${Build.VERSION.SDK_INT})")
            appendLine("دستگاه: ${Build.MANUFACTURER} ${Build.MODEL}")
            appendLine("آدرس داشبورد: ${dashboardUrl ?: "هنوز متصل نشده"}")
            appendLine()
            appendLine("آخرین خرابی:")
            appendLine(crashText ?: "خرابی ثبت‌شده‌ای وجود ندارد.")
            appendLine()
            appendLine("رویدادهای برنامه:")
            appendLine(savedLogs.ifBlank { "رویدادی ثبت نشده است." })
            appendLine()
            appendLine("رویدادهای این نشست:")
            appendLine(diagnostics.joinToString("\n").ifBlank { "خالی" })
        }
        val scroll = ScrollView(this)
        val body = TextView(this).apply {
            this.text = text
            textSize = 12f
            setTextColor(Color.WHITE)
            setPadding(dp(14), dp(12), dp(14), dp(12))
            textDirection = View.TEXT_DIRECTION_LTR
        }
        scroll.addView(body)
        AlertDialog.Builder(this)
            .setTitle("گزارش خرابی و عیب‌یابی")
            .setView(scroll)
            .setPositiveButton("کپی گزارش") { _, _ ->
                val clipboard = getSystemService(Context.CLIPBOARD_SERVICE) as ClipboardManager
                clipboard.setPrimaryClip(ClipData.newPlainText("ADA diagnostic report", text))
                addLog("گزارش عیب‌یابی کپی شد")
            }
            .setNeutralButton("اشتراک‌گذاری") { _, _ ->
                val send = Intent(Intent.ACTION_SEND).apply {
                    type = "text/plain"
                    putExtra(Intent.EXTRA_SUBJECT, "گزارش خرابی دستیار آدا")
                    putExtra(Intent.EXTRA_TEXT, text)
                }
                startActivity(Intent.createChooser(send, "ارسال گزارش آدا"))
            }
            .setNegativeButton("بستن", null)
            .show()
    }

    private fun dp(value: Int): Int = (value * resources.displayMetrics.density).toInt()

    companion object {
        private const val REQUEST_RECORD_AUDIO = 741
        private const val SERVICE_TYPE = "_http._tcp."
        private const val PREFS = "ada_diagnostics"
        private const val KEY_LAST_CRASH = "last_crash"
        private const val KEY_DIAGNOSTICS = "diagnostic_logs"
        private const val KEY_SERVER_ADDRESS = "server_address"
        private const val CRASH_FILE = "last-crash-report.txt"
    }
}
