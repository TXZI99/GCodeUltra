<div align="center">

[English](README.md) · **Türkçe**

<img src="docs/images/mark.png" alt="" width="68">

# GCodeUltra

**Windows için masaüstü ve terminalde çalışan kodlama asistanı**

Projeyi masaüstünde açın, görevi terminalden devralın. Modeli ve GPU’yu aynı uygulamadan yönetin.

[![Windows testleri](https://github.com/TXZI99/GCodeUltra/actions/workflows/windows.yml/badge.svg?branch=main)](https://github.com/TXZI99/GCodeUltra/actions/workflows/windows.yml)
[![Sürüm](https://img.shields.io/badge/v1.1.0-%C3%B6n_s%C3%BCr%C3%BCm-45d6bf?style=flat-square)](https://github.com/TXZI99/GCodeUltra/releases/tag/v1.1.0)
[![Lisans](https://img.shields.io/badge/Lisans-CC_BY--NC--SA_4.0-475569?style=flat-square)](LICENSE)

**[Windows x64 için indir](https://github.com/TXZI99/GCodeUltra/releases/download/v1.1.0/GCodeUltra-Setup.exe)** · [Kurulum](#kurulum) · [Bulut bağlantısı](#bulut) · [Komutlar](#komutlar) · [Sorun giderme](#yardim)

![GCodeUltra, Orbit projesinde /scan ile iki Python dosyası ve bir Markdown dosyasını yerel olarak sayıyor](docs/images/scan.gif)

<sub>Orbit örnek projesi · Yerel tarama · Model veya bulut hesabı gerekmez</sub>

</div>

## Nereden başlamalıyım?

| Hedef | İlk adım | Gerekenler |
| --- | --- | --- |
| Bir klasörün içeriğini özetlemek | **Projeyi tara** | Windows x64 |
| Kod inceletmek veya düzenletmek | `/plan` ile kapsamı belirleyin | Bağlı model |
| Masaüstündeki işi terminalden sürdürmek | Aynı klasörde `gcu` ve ardından `/takeover` | Çalışan görev |
| Google Cloud’da model çalıştırmak | **GPU yönetimi → Fiyat ve süre** | Faturalandırması açık proje, uygun kota ve stok |

> [!WARNING]
> GCodeUltra ücretsiz bir topluluk projesidir. **Bulut kaynakları ücret oluşturabilir.** Kredi koruması açıkken de kartınızdan ücret çekilebilir. Bu ön sürümde gerçek GPU kurulumu, bağlantı kesintisinde silme ve kalıcı depolama uçtan uca doğrulanmadı.

<a id="kurulum"></a>
## Kurulum

**1.1.0 sürümünde dil seçimi** · İlk açılış İngilizcedir. Sol menüde **Settings · Language** alanından **Türkçe** seçin. Terminalde `gcu language tr` veya `gcu language en`, açık oturumda `/language tr` veya `/language en` kullanın. Tercih tüm projelerde masaüstü ve terminal için ortaktır. Eski mesajlar ve harici araç çıktıları özgün dilinde kalır.

### 1. Windows paketini indirin

[Kurulum dosyasını](https://github.com/TXZI99/GCodeUltra/releases/download/v1.1.0/GCodeUltra-Setup.exe) ve [SHA256SUMS.txt listesini](https://github.com/TXZI99/GCodeUltra/releases/download/v1.1.0/SHA256SUMS.txt) aynı klasöre kaydedin. Hazır paketi kullanmak için ayrıca Python veya Git Bash kurmanız gerekmez.

### 2. Dosyayı doğrulayın

Kurulum dosyası **dijital imzasızdır**. İndirme klasöründe PowerShell açıp aşağıdaki kontrolü çalıştırın.

```powershell
$hash = (Get-FileHash .\GCodeUltra-Setup.exe -Algorithm SHA256).Hash
$listed = Get-Content .\SHA256SUMS.txt | Where-Object { $_ -match '  GCodeUltra-Setup\.exe$' }
if ($listed -ne "$hash  GCodeUltra-Setup.exe") { throw "Dosya doğrulanamadı. Kurulumu durdurun." }
"SHA-256 eşleşti."
```

### 3. Kurup ilk projeyi açın

1. Eşleşme mesajını gördükten sonra `GCodeUltra-Setup.exe` dosyasını çalıştırın ve kurulum sihirbazını tamamlayın.
2. Başlat menüsünden **GCodeUltra** uygulamasını açın.
3. Sol üstte **Proje seç** düğmesine basın. İlk deneme için güvendiğiniz küçük bir klasör seçin.
4. **Projeyi tara** düğmesine basın. Dosya sayısını, toplam boyutu ve uzantı dağılımını görmelisiniz. Bu işlem GPU başlatmaz.

<details>
<summary>Masaüstü görünümünü aç</summary>

![Örnek proje seçilmişken sohbet, yerel tarama ve izin modu](docs/images/workspace.png)

</details>

### 4. Terminalden deneyin

Aynı proje klasöründe **yeni bir PowerShell veya Git Bash** açın.

```powershell
gcu --version
gcu scan
gcu
```

İlk komutta `GCodeUltra 1.1.0` görmelisiniz. İkinci komut yerel taramayı çalıştırır. Üçüncü komut etkileşimli oturumu açar. Burada `/help` ile komut listesini görebilirsiniz.

<a id="bulut"></a>
## Google Cloud’a bağlanma

Yerel tarama için bu bölümü atlayabilirsiniz. Mevcut bir model tüneliniz varsa önce `gcu status` ile bağlantıyı kontrol edin.

### 1. Hesap ve proje

Google Chrome ve Windows OpenSSH istemcisi gerekir. **Google Cloud → Google ile giriş** üzerinden oturum açın. Google Cloud CLI eksikse uygulama kurulum için onay ister.

1. **Projeleri listele** ile hesabınızdaki projeleri bulun. Proje kimliğini ve varsayılan konumu kontrol edin.
2. **Projeyi bağla** ve ardından **Durumu doğrula** düğmelerini kullanın. Yeni proje, faturalandırma bağlantısı ve API etkinleştirme adımlarındaki onayları ayrı ayrı okuyun.
3. Kredi kullanacaksanız **Kredi ekranını bağla** ile açılan ayrı Chrome profilinde doğru hesaba giriş yapın. **Yenile** ile bakiyeyi kontrol edin. Uygulama yalnızca *Welcome credit* satırını okur. Seçtiğiniz hizmetin kredi kapsamını ayrıca kontrol edin.

![Google Cloud proje bağlantısı ve Welcome Credit doğrulama alanları](docs/images/cloud.png)

### 2. GPU ve modeli birlikte seçin

**Model kütüphanesi** ekranında önce ekran kartını, ardından modeli seçin. İlk denemede bağlamı **Otomatik**, depolamayı **Geçici disk** olarak bırakın. Seçim bir sonraki oturuma uygulanır.

![G4, L4 ve A100 profillerinde model, bağlam ve tahmini VRAM kullanımının değişimi](docs/images/profiles.gif)

Bellek tahmini kart kapasitesini aşıyorsa daha küçük bir model veya daha kısa bağlam deneyin. `/matrix` ile çalıştırıcı desteğini, `/vram g96 q2-q4_k_m` ile bellek tahminini inceleyin. Model ağırlıkları kurulum paketinde bulunmaz.

<details>
<summary>Model kütüphanesi ve Hugging Face ekranını aç</summary>

![Hugging Face alanı ve hazır Qwen modellerinin listesi](docs/images/models.png)

</details>

### 3. Önce fiyatı görün

**GPU yönetimi** sayfasında konum, süre, para birimi ve korunacak rezervi seçin. **Fiyat ve süre** yalnızca tahmin üretir. Otomatik fiyat hesabına %20 pay eklenir. Trafik, vergi ve kalıcı depolama ayrıca ücretlendirilebilir.

![GPU yönetiminde Spot oturum seçenekleri, rezerv, SSH bağlantısı ve silme düğmesi](docs/images/gpu.png)

### 4. Oturumu başlatın ve bağlanın

Maliyeti ve veri konumunu kabul ediyorsanız **Korumalı başlat** seçeneğini kullanın. **Durum** ekranından kurulumu izleyin. Model hazır olduğunda **SSH bağlan** düğmesine basın ve proje sohbetine dönün. İlk göreviniz için salt okunur bir plan isteyebilirsiniz.

```text
/plan Bu projede testler nasıl çalışıyor? Eksik testleri dosya adlarıyla listele.
```

### 5. İşiniz bitince kaynakları kontrol edin

**Aramayı durdur** yeni denemeleri keser. Gönderilmiş bir istek yine de tamamlanabilir. **Durum** ekranını kontrol edin. Açılmış sunucuyu kaldırmak için **VM ve diski sil** seçeneğini kullanın.

```powershell
gcu cloud session
gcu cloud stop
```

`SIL` onayından önce sunucu adını kontrol edin. Sonrasında [VM listesinden](https://console.cloud.google.com/compute/instances) ve [disk listesinden](https://console.cloud.google.com/compute/disks) sonucu doğrulayın. Pencereyi kapatmak kaynakları silmez. Kalıcı diskler ve Cloud Storage nesneleri ayrı yönetilir.

[Spot araması, kredi sınırları ve depolama rehberi →](docs/operations.md)

<a id="komutlar"></a>
## Günlük kullanım

PowerShell’de `gcu` yazarak sohbeti açın. Aşağıdaki komutları sohbet satırına girin.

| Komut | İşlev |
| --- | --- |
| `/language tr` · `/language en` | Masaüstü ve terminal dilini birlikte değiştirir. |
| `/manual` · `/auto` · `/handsfree` | Proje izinlerini değiştirir. Varsayılan mod Auto’dur. |
| `/plan hedef` · `/grill-me hedef` | Plan çıkarır veya gereksinimleri sorularla netleştirir. |
| `/agent görev` · `/go` | Bir görevi yürütür veya önceki planı uygular. |
| `/team hedef` | Geliştirme, test önerileri ve inceleme için alt ajanları çalıştırır. |
| `/review src/main.py` | Dosyayı iki ayrı bakış açısından inceler. |
| `/web konu` | Proje bağlamında araştırma yapar. Normal ajan görevlerinde de otomatik araştırma yapılabilir. |
| `/tasks` · `/attach` · `/takeover` | Terminalde görevleri listeler, canlı izler veya kontrolü devralır. |
| `/resume` · `/continue` | Eski bir oturumu açar veya yarım kalan görevi sürdürür. |
| `/git diff` · `/undo` | Farkları gösterir veya son kayıtlı dosya düzenlemesini geri alır. |

> [!TIP]
> İlk görevde `/manual` kullanın. `/handsfree` seçimi proje için kalıcıdır. Komutlar Windows hesabınızın yetkileriyle çalışır. `/undo` terminal komutlarının yan etkilerini geri alamaz.

### Veri gizliliği

Yerel tarama dosya istatistiklerini bilgisayarda hesaplar. Ajan çalışırken görev metni, okunan dosya içerikleri ve araç çıktıları bağlı modele gidebilir. Web aramasında sorgular arama hizmetine iletilir. Gizli anahtarları ve özel bağlantıları görevlerden uzak tutun.

Oturum verileri `%LOCALAPPDATA%\GCodeUltra` altında saklanır. Windows DPAPI görev komutlarını ve çıktılarını korur. Proje yolları, zamanlar ve durum bilgileri açık kalır.

<a id="yardim"></a>
## Sorun giderme

| Belirti | Kontrol |
| --- | --- |
| `gcu` bulunamadı | Terminali yeniden açın. Varsayılan kurulumda PowerShell’den `& "$env:LOCALAPPDATA\Programs\GCodeUltra\gcu.exe" --version` komutunu deneyin. |
| Tünel çevrimdışı | `gcu cloud session` ile durumu kontrol edin. Model hazırsa `gcu cloud connect` ve ardından `gcu status` çalıştırın. |
| Kredi okunamıyor | Ayrı Chrome profilindeki hesabı ve faturalandırma projesini kontrol edin. Bakiyeyi doğrulamadan ücretli moda geçmeyin. |
| Spot kapasitesi bulunamıyor | Aramayı durdurmak için ayrı bir terminalde `gcu cloud cancel` çalıştırın. Ardından oturum durumuna bakın. |

## Geliştiriciler için

[1.1.0 kaynak ZIP’ini indirin](https://github.com/TXZI99/GCodeUltra/releases/download/v1.1.0/GCodeUltra-source.zip) veya depoyu klonlayın.

Windows x64 ve Python 3.12 ile depoyu klonladığınız klasörde çalıştırın.

```powershell
python -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements.lock
.\.venv\Scripts\python.exe -X utf8 -m unittest discover -s tests
.\.venv\Scripts\python.exe desktop.py --self-test
.\.venv\Scripts\python.exe desktop.py
```

[Katkı rehberi](CONTRIBUTING.md) · [Güvenlik bildirimi](SECURITY.md) · [Kaldırma](docs/UNINSTALL.md) · [Paketleme ve gelişmiş kullanım](docs/operations.md)

## Lisans ve atıf

GCodeUltra, [HacxGPT-CLI](https://github.com/HacxGPT-Official/HacxGPT-CLI) tabanlı bileşenler içerir. Uyarlamalar [CC BY-NC-SA 4.0](LICENSE) kapsamında ticari olmayan kullanım için paylaşılır. [Özgün lisans](third_party/HacxGPT-LICENSE.txt) ve [üçüncü taraf bildirimleri](third_party/) depoda bulunur. Model lisanslarını kullanımdan önce ayrıca inceleyin.
