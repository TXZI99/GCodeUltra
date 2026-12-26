# Güvenlik Politikası (Security Policy)

## Güvenlik Açığı Bildirimi

Bir güvenlik açığı (ör. yetkisiz komut çalıştırma, kimlik bilgisi sızıntısı, bulut kaynak silme hatası veya DPAPI/yerel servis zafiyeti) bulursanız lütfen herkese açık Issue açmak yerine depo sahibine **GitHub Security Advisories** (Private Vulnerability Reporting) üzerinden bildirin.

Bildiriminizde şunları paylaşmanız incelemeyi hızlandırır:
- Etkilenen GCodeUltra sürümü (`gcu --version`)
- Sorunun adımları ve beklenen/gerçekleşen davranış
- Mümkünse kişisel anahtar veya proje kimliği içermeyen en küçük yeniden üretim örneği

## Güvenlik ve Maliyet Sınırları

- **Yerel veri koruması:** Aktif oturum kayıtları ve yerel arka plan servisi erişim anahtarı (`daemon.bin`) Windows DPAPI ile yalnızca geçerli Windows kullanıcı hesabına bağlı olarak şifrelenir.
- **Kredi koruması:** Varsayılan olarak açıktır; kalan promosyon kredisi doğrulanamazsa korumalı başlatma engellenir. Yine de hiçbir yazılım Google Cloud kart çekimini %100 garanti edemez.
- **Bağlantı kesintisi koruması:** Varsayılan 15 dakika (ayarlardan 1–1440 dk) bağlantı kesintisinde yerel izleyici ve sunucu tarafı watchdog devreye girer.
- **Uzak kod çalıştırmama:** Hugging Face depolarından gelen özel kodlar (`--trust-remote-code`) otomatik çalıştırılmaz; proje depolarından izin veya MCP sunucusu otomatik içe aktarılmaz.
- **Dijital kod imzası:** `GCodeUltra-Setup.exe` topluluk sürümü şu anda **dijital imzasızdır** (Windows SmartScreen uyarısı gösterebilir). Kurulum öncesinde `SHA256SUMS.txt` doğrulaması yapılması önerilir.
