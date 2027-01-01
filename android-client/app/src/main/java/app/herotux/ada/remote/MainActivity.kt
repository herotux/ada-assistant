package app.herotux.ada.remote

import android.app.Activity
import android.content.Intent
import android.graphics.Color
import android.net.nsd.NsdManager
import android.net.nsd.NsdServiceInfo
import android.net.Uri
import android.os.Bundle
import android.view.Gravity
import android.view.View
import android.webkit.WebResourceRequest
import android.webkit.WebView
import android.webkit.WebViewClient
import android.widget.Button
import android.widget.LinearLayout
import android.widget.ProgressBar
import android.widget.TextView
import java.net.Inet4Address
import java.net.InetAddress

class MainActivity : Activity() {
    private lateinit var nsd: NsdManager
    private lateinit var root: LinearLayout
    private lateinit var status: TextView
    private lateinit var detail: TextView
    private lateinit var progress: ProgressBar
    private lateinit var retry: Button
    private lateinit var web: WebView

    private var discoveryListener: NsdManager.DiscoveryListener? = null
    private var discovering = false
    private var resolving = false
    private var dashboardUrl: String? = null
    private var dashboardHost: String? = null
    private var resumed = false

    override fun onCreate(savedInstanceState: Bundle?) {
        super.onCreate(savedInstanceState)
        nsd = getSystemService(NSD_SERVICE) as NsdManager
        buildUi()
    }

    private fun buildUi() {
        root = LinearLayout(this).apply {
            orientation = LinearLayout.VERTICAL
            gravity = Gravity.CENTER_HORIZONTAL
            setPadding(dp(22), dp(28), dp(22), dp(18))
            setBackgroundColor(Color.rgb(9, 14, 27))
        }
        val title = TextView(this).apply {
            text = "آدا"
            textSize = 30f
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
            text = "جست‌وجوی دوباره"
            setOnClickListener {
                dashboardUrl = null
                dashboardHost = null
                web.visibility = View.GONE
                showDiscovery()
                startDiscovery()
            }
        }
        web = WebView(this).apply {
            visibility = View.GONE
            settings.javaScriptEnabled = true
            settings.domStorageEnabled = true
            settings.loadsImagesAutomatically = true
            webViewClient = object : WebViewClient() {
                override fun shouldOverrideUrlLoading(view: WebView, request: WebResourceRequest): Boolean {
                    val uri = request.url
                    val allowedHost = dashboardHost
                    if (uri.scheme == "http" && uri.host == allowedHost) return false
                    if (uri.scheme == "https" && uri.host == allowedHost) return false
                    if (uri.scheme == "http" || uri.scheme == "https") {
                        startActivity(Intent(Intent.ACTION_VIEW, uri))
                        return true
                    }
                    return true
                }
            }
        }

        root.addView(title, LinearLayout.LayoutParams(-1, dp(56)))
        root.addView(status, LinearLayout.LayoutParams(-1, dp(54)))
        root.addView(detail, LinearLayout.LayoutParams(-1, dp(58)))
        root.addView(progress, LinearLayout.LayoutParams(dp(42), dp(42)))
        root.addView(retry, LinearLayout.LayoutParams(-1, dp(52)))
        root.addView(web, LinearLayout.LayoutParams(-1, 0, 1f))
        setContentView(root)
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

    override fun onDestroy() {
        stopDiscovery()
        web.destroy()
        super.onDestroy()
    }

    private fun startDiscovery() {
        if (!resumed || discovering || dashboardUrl != null) return
        resolving = false
        showDiscovery()
        val listener = object : NsdManager.DiscoveryListener {
            override fun onDiscoveryStarted(serviceType: String) {
                discovering = true
                status.text = "در حال پیدا کردن رزبری‌پای…"
            }

            override fun onServiceFound(service: NsdServiceInfo) {
                if (service.serviceType.trimEnd('.') != SERVICE_TYPE.trimEnd('.')) return
                if (!service.serviceName.contains("ADA Dashboard", ignoreCase = true)) return
                if (resolving || dashboardUrl != null) return
                resolving = true
                status.text = "سرویس آدا پیدا شد؛ در حال اتصال…"
                try {
                    @Suppress("DEPRECATION")
                    nsd.resolveService(service, object : NsdManager.ResolveListener {
                        override fun onResolveFailed(info: NsdServiceInfo, errorCode: Int) {
                            resolving = false
                            detail.text = "اتصال به سرویس ناموفق بود. دوباره جست‌وجو کن."
                        }

                        override fun onServiceResolved(info: NsdServiceInfo) {
                            val address = chooseAddress(info.host)
                            if (address == null || info.port <= 0) {
                                resolving = false
                                detail.text = "آدرس معتبر برای داشبورد دریافت نشد."
                                return
                            }
                            val host = if (address is Inet4Address) address.hostAddress
                                else "[${address.hostAddress}]"
                            dashboardHost = address.hostAddress
                            dashboardUrl = "http://$host:${info.port}/"
                            status.text = "به دستیار آدا متصل شدی"
                            detail.text = "${info.serviceName} · ${info.port}"
                            progress.visibility = View.GONE
                            retry.visibility = View.GONE
                            web.visibility = View.VISIBLE
                            web.loadUrl(dashboardUrl!!)
                            stopDiscovery()
                        }
                    })
                } catch (_: Exception) {
                    resolving = false
                    detail.text = "خطا در دریافت نشانی سرویس."
                }
            }

            override fun onServiceLost(service: NsdServiceInfo) {
                if (dashboardUrl == null) detail.text = "سرویس از شبکه خارج شد؛ در حال جست‌وجو…"
            }

            override fun onDiscoveryStopped(serviceType: String) {
                discovering = false
            }

            override fun onStartDiscoveryFailed(serviceType: String, errorCode: Int) {
                discovering = false
                nsd.stopServiceDiscovery(this)
                status.text = "شروع جست‌وجو ناموفق بود"
                detail.text = "Wi-Fi را بررسی کن و دوباره تلاش کن."
                progress.visibility = View.GONE
                retry.visibility = View.VISIBLE
            }

            override fun onStopDiscoveryFailed(serviceType: String, errorCode: Int) {
                nsd.stopServiceDiscovery(this)
            }
        }
        discoveryListener = listener
        try {
            nsd.discoverServices(SERVICE_TYPE, NsdManager.PROTOCOL_DNS_SD, listener)
        } catch (_: Exception) {
            discovering = false
            status.text = "امکان جست‌وجوی شبکه وجود ندارد"
            detail.text = "دسترسی شبکه را بررسی کن و دوباره تلاش کن."
            progress.visibility = View.GONE
            retry.visibility = View.VISIBLE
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
    }

    private fun stopDiscovery() {
        val listener = discoveryListener ?: return
        if (discovering) {
            try { nsd.stopServiceDiscovery(listener) } catch (_: Exception) {}
        }
        discovering = false
        discoveryListener = null
    }

    private fun dp(value: Int): Int = (value * resources.displayMetrics.density).toInt()

    companion object {
        private const val SERVICE_TYPE = "_http._tcp."
    }
}
