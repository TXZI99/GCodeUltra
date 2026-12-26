# GCU · GCodeUltra

Windows için masaüstü ve terminal uygulaması · **1.0.0**. Bulut oturumları gerçek ücret doğurabilir. Karttan çekim olmayacağı garanti edilemez. Kurulum dosyası (`GCodeUltra-Setup.exe`) şu anda **dijital imzasızdır**; kurulum öncesi `SHA256SUMS.txt` doğrulaması önerilir.

## İlk çalışma

1. Kurulumdan sonra Başlat menüsünden GCodeUltra'yı açın veya yeni bir terminalde proje klasörüne geçip `gcu` çalıştırın. PATH çakışırsa kurulum klasöründeki `gcu.exe` dosyasını tam yoluyla çağırın.
2. **Proje seç** ile güvendiğiniz bir proje açın. **Projeyi tara** veya `gcu scan` dosya adlarını ve boyutlarını yerel olarak inceler. **Model kütüphanesi** yalnızca herkese açık Hugging Face bilgilerini sorgular. **Maliyet hesabı** son okunan bakiye ve profilin fiyat önizlemesiyle açılır. Sıfır rezerv yalnızca senaryo hesabında kullanılabilir.
3. Model için mevcut güvenilir G4 tünelini kullanın veya aşağıdaki kurulumu izleyin. `gcu status` yerel 18100 portundaki modeli denetler.

## Sohbet animasyonu

Karşılama ekranındaki dalga fare hareketine tepki verir. Sohbet başladığında mesaj alanının üzerine küçülür. Ajan isteği sürerken hızlanıp mora döner ve işlem sona erdiğinde sakinleşir. Hareket, görev durumunu gösterir. Modelin iç işlem aşamalarını ölçmez. Başka bir sekmeye geçmek veya pencereyi küçültmek animasyonu duraklatır. Yeni sohbet açmak dalgayı karşılama ekranına döndürür.

## Model ve GPU seçimi

**Model kütüphanesi** ve **GPU yönetimi** aynı seçimi kullanır. Seçim bir sonraki başlatma için kaydedilir. Çalışan VM değiştirilmez. SSH bağlandıktan sonra proje sohbeti tüneldeki modeli kullanır. Bağlantı kesilirse taslak korunur. Enter gönderir, Shift+Enter yeni satır açar.

- G4 96 GB için Maya ve Qwen, diğer kartlar için belleğe göre Qwen profilleri sunulur. Paylaşımlı G4 12/24/48 GB, bağlı konumda elle fiyat ve vGPU hizmet hesabı onayı ister. T4, L4, A100 40/80 ve H100 80 GB için donanım ve fiyat profilleri deneysel. Stok, kota, sürücü ve model uyumluluğu değişebilir.
- Bir Hugging Face deposunu inceleyip tek parçalı GGUF seçin. Sürüm ve SHA-256 doğrulanabilir olmalı. Ağırlıklar VRAM'in %82'sini geçmemelidir. Bu eşik bağlamın sığacağını garanti etmez. Ajan araç desteği modele bağlıdır. Model lisansını kontrol edin.
- CLI için varsayılan profil `g96/maya`. Örneğin `gcu cloud preview 0 TRY auto 2000 profile=l4/q2-q4_k_m`. Başlatma komutunda profil en sona gelir.
- CLI ve uygulama son bakiye, fiyat ve durum bilgilerini yerelde paylaşır. Görüntülenen zaman son sorguya aittir. Önbellek başlatma yetkisi sağlamaz. Maliyet ekranındaki canlı fiyat sorgusu GPU ekranındaki seçimi ve rezervi kullanır.

## Google Cloud ve kredi koruması

1. **Google Cloud** sayfasında hesabı bağlayın. `gcu cloud login` eksik SDK için onaylı kurulumu ve tarayıcıda girişi başlatır. Mevcut hesap varsa `gcu cloud projects` yeterli. Google Chrome ve Windows OpenSSH gerekir.
2. `gcu cloud setup PROJE us-central1-b` seçili projeyi denetler. Yeni proje için setup yerine create kullanın. Proje oluşturma, mevcut faturalandırma hesabını bağlama ve Compute API etkinleştirme ayrı onay gerektirir. `gcu cloud status` bölgeyi denetler. Kota veya stok garanti edilmez.
3. `gcu cloud credit` ile ayrı Chrome profilinde Google hesabına giriş yapın. `gcu cloud check` bağlı hesabın Welcome credit satırını okur. Sayfa değişirse veya oturum kapanırsa okuma başarısız olabilir. Diğer promosyonlar hesaba katılmaz.
4. **GPU yönetimi → Fiyat ve süre** veya `gcu cloud preview 0 TRY auto 2000` sunucu açmadan hesaplar. 0 krediye göre süreyi, 2000 ise korunacak bakiyeyi belirtir. Saatlik gideri boş bırakınca GCU, projenin desteklediği tüm bölgelerde seçilen makine için [Google Cloud Pricing API](https://docs.cloud.google.com/billing/docs/how-to/get-pricing-information-api) üzerinden güncel liste fiyatlarını alır. Eksik ürün kodlu bölgeler atlanır. GPU, vCPU, RAM, disk, varsa yerel SSD ve IPv4 toplamına %20 tahmin payı eklenir. Ağ trafiği, vergi ve özel sözleşme fiyatları hesaplanmaz. Saatlik gideri elle doldurursanız doğrudan o rakam kullanılır.
5. Yalnız ücret riskini kabul ediyorsanız **Korumalı başlat** seçin. CLI biçimi `gcu cloud start DAKİKA TRY SAATLİK REZERV wait`. Varsayılan profil G4 Spot 96 GB, Maya ve 260 GB geçici disk kullanır. Kurulum süreye dahildir. Örnek komut `gcu cloud start 0 TRY auto 2000 wait`. Otomatik süre yalnız korumalı kullanımda açılır. Ücretli seçenek açık bir dakika değeri gerektirir. Kapsamı kullanıcı doğrular. Kredi okuması tek başına bu giderlerin krediden düşeceğini kanıtlamaz. Ücretli seçenek yalnız ilgili oturum için kredi denetimini kapatır.
6. `gcu cloud session` günlük ve durumu gösterir. Model hazır olduğunda `gcu cloud connect` SSH tünelini açar. `gcu cloud stop` ve SIL onayıyla bu GCU oturumunun VM ve geçici diskini silin. Sonucu Cloud Console üzerinden de denetleyin. Eski G4 başlatıcısı ayrı çalışır.

### Otomatik bölge araması

En ucuz bölge seçiliyken (terminalde `auto`) önizleme tüm fiyatları sıralar ve en ucuz konumun süresini gösterir. Fiyat, stok garantisi vermez. Başlatma onayı tüm aday bölgeleri kapsar. Veri farklı ülkelerde işlenebilir. Yalnız bağlı konumu seçmek için terminalde `auto` yerine `local` yazın veya elle saatlik tutar girin.

GCU önce en düşük toplam fiyatlı bölgedeki konumları dener. Her konum için krediyle çalışabilecek süreyi yeniden hesaplar. Fiyatı eksik bölgeleri atlar. İlk başarılı VM isteğinde durur. Kapasite veya kota hatası kesinleşir ve VM ile disk görünmezse sıradakine geçer. Belirsiz istekte yeni VM açmaz. Tüm uygun konumlar doluysa 60 saniye bekleyip fiyatları yeniler. Başlangıçta onaylanan en yüksek saatlik tahmin aşılmaz. Uzun aramalarda fiyatlar beş dakika sonra yeniden sorgulanır.

**Aramayı durdur** veya başka terminalde `gcu cloud cancel` ile yeni denemeleri durdurun. Gönderilmiş istek tamamlanabilir. `gcu cloud session` ile kontrol edin. Açılmış oturumu silmek için `gcu cloud stop` kullanın.

Korumalı modda ilk doğrulama zorunludur. Yerel izleyici yaklaşık 5 dakikada bir bakiyeyi ve otomatik modda fiyatları tekrar okur. Fiyat düşüşünde baştaki süre uzamaz. Güncel tahmin kalan süreyi karşılamazsa erkenden silmeyi dener. Otomatik fiyat veya kredi ilk başta okunamazsa korumalı oturum açılmaz. Rezerv yetersizse silmeyi dener. Okuma kesilince wait 10 dakika bekler, immediate hemen silmeyi dener, estimate süre sınırına kadar tahminle devam eder. Gecikmiş raporlar için önceki oturum tahminleri 48 saat ek rezerv sayılır. Bu yüzden kullanılabilir süre düşük görünebilir.

Bilgisayar kapalıyken yerel kontroller çalışmaz. VM isteğine başlangıçta hesaplanan [Google Cloud süre sınırı](https://docs.cloud.google.com/compute/docs/instances/limit-vm-runtime) ve silme eylemi eklenir. Süre, kullanılabilir kredi eksi rezerv ve bekleyen giderler üzerinden tam dakikaya aşağı yuvarlanır. Kredi bitiş tarihi için güvenlik payı ve Google Cloud’un 120 günlük teknik üst sınırı uygulanır. Oturum kendiliğinden uzatılmaz. VM ve disk kaybolduğunda erken kapanan oturumun tahmini gideri geçen dakikalar üzerinden yeniden hesaplanır. Bağlantı kopunca anında kapanma garantisi yoktur. Veri kaybını önlemek için geçici diskte kalıcı iş saklamayın.

## Komutlar

- `/plan hedef` ile proje incelemesi, `/agent görev` ile düzenleme, `/review src/main.py` ile iki salt okunur inceleme ve birleşik rapor. İnceleme test çalıştırmaz.
- `/history`, `/resume`, `/resume 1`, `/continue`, `/new`. Son kayıt proje bazında paylaşılır. Aktif bir komut sürerken diğer arayüzden ikinci komut engellenir. İşlem tamamlanınca veya kesilince görev devralınabilir. Canlı ekran yansıtma yoktur.
- `/manual`, `/auto`, `/handsfree`. Varsayılan Auto düşük riskli düzenlemeleri uygulayabilir. Manual dosya değişikliği ve terminal işlemleri öncesinde sorar. Handsfree seçili proje için kalıcıdır. Yerel betikler hesabınızın erişebildiği diğer dosyalara da erişebilir. Yalnız güvendiğiniz projelerde kullanın.
- `/undo` son kayıtlı dosya değişikliğini geri alır. Betiklerin yan etkilerini geri almaz. Kullanıcı değişikliği varsa üzerine yazmak yerine durur. Önce projenizi yedekleyin.
- `/web` veya `/web ihtiyacın olan ne varsa araştır` seçili projenin dosya örneklerini, proje geçmişini ve etkin oturumun son dört konuşmasını dikkate alır. Model dosya okuyabilir ve birden fazla teknik sorgu yapabilir. Konu belirsizse açıklama isteyebilir. Bu mod dosya değiştiremez ve terminal komutu çalıştıramaz. Bulgular proje geçmişine eklenir.
- `/web Unity Rigidbody2D çarpışma ayarlarını incele` gibi bir istekle konuyu daraltın. `/web https://...` veya `/web site:...` ile doğrudan bir kaynağa yönelin. Web için Google Chrome ve bağlı model gerekir. Normal ajan görevinde `/web` yazmanız gerekmez. Bir görev verin, örneğin “Projeyi güncel SDK sürümüne uyarla ve test et.” Ajan kendisi sorgu yapabilir. Ayrıca güncel sürüm veya doküman ihtiyacı, bağımlılık hatası, tekrarlayan başarısız komutlar ve bazı belirsizlik ifadelerinde model ek bir araştırma değerlendirmesi yapar. Yeni bir kaynak bulursa önerdiği işlemi yeniden değerlendirir. Yalnız istenen düzenlemeler proje izinlerine göre uygulanır. Otomatik arama istemiyorsanız göreve “internete çıkma” ekleyin. Bu seçenek ajanın web aracını kapatır. Terminal programlarının ağ erişimini engellemez. Plan veya görüşme modundan uygulamaya geçmek için `/agent` kullanın. Arama terimleri arama hizmetine, kaynak özetleri ve görev için okunan içerikler modele gider. Gizli bilgi süzgeçleri eksiksiz değildir. Hassas depoları ve gizli bağlantıları kullanmayın.

## Sınırlar ve Özellik Özeti (`1.0.0`)

- **Sunucu ve kredi koruması:** Varsayılan 15 dk (ayarlardan 1–1440 dk) bağlantı kesintisi zamanlayıcısı, sunucu tarafı watchdog, son pencere kapanış diyaloğu, görev bitince otomatik kapatma ve tek oturumluk ücretli onay.
- **Tam masaüstü-terminal senkronizasyonu:** DPAPI korumalı ortak yerel arka plan servisi (`gcu --daemon`), `/attach` canlı izleme, `/takeover` devralma ve `/tasks` geçmişi.
- **Model ve GPU yönetimi:** 4 çalıştırıcı (`llama.cpp`, `Project Maya`, `ExLlamaV3`, `vLLM`), bağlam / KV önbellek / GPU katmanı / speculative decoding ayarları, `/vram` bellek planlayıcı ve `/matrix` doğrulama tablosu.
- **Kalıcı model depolama:** Geçici disk, Ekonomik Cloud Storage (`gcs`) ve Hızlı Persistent Disk (`pd`), depolama bütçesi, onaylı temizlik ve akıllı bölge önceliği (`/storage`).
- **Çok ajanlı kodlama ve geliştirici araçları:** İzole çalışma alanlarında `/team` paralel alt ajanlar, tek GPU görev kuyruğu, Handsfree dahil 3 yönlü akıllı birleştirme, `/memory`, `/cmd`, `/todo`, `/git` (yan yana fark dahil) ve `/mcp`.
- Oturum içerikleri Windows DPAPI ile korunur. Yerel ayarlar, proje yolları ve kayıtlar `%LOCALAPPDATA%\GCodeUltra` altında tutulur. Kaldırma adımları için [docs/UNINSTALL.md](docs/UNINSTALL.md), güvenlik bildirimleri için [SECURITY.md](SECURITY.md), katkı kuralları için [CONTRIBUTING.md](CONTRIBUTING.md) dosyalarına bakın. Gerçek ücretli GPU doğrulaması kullanıcı hesabında ayrı bütçe ve onay ile yapılmalıdır.

## 1.0.0 yayın adayı

Bulut senaryoları yerel benzetimlerle sınandı. Gerçek GPU, kalıcı disk ve Cloud Storage doğrulaması bekliyor.

- /team alt ajanları dosyaları arar. İlgili içerikler bağlı modele gönderilir. Düzenlemeler proje izinlerinden geçer ve /undo için yedeklenir. Test ajanı test kodu önerir, testleri ayrıca çalıştırın.
- Windows DPAPI görev komutlarını ve çıktılarını korur. Eski kayıtlar servis ilk başladığında dönüştürülür. Proje yolu, durum ve zaman bilgileri açık tutulur.
- Bağlantı denetimi kurulum başlarken devreye girer. Yerel gözetmen VM meta verisini yeniler. Sinyal kesilince konuk işletim sistemi kapanmayı dener. Silmeyi ve geçici disk kontrolünü yerel gözetmen yürütür. Bilgisayar kapanırsa kaynakların silinmesini Google Cloud üzerinden ayrıca doğrulayın. Arka plan seçimi için bilgisayar ve gözetmen açık kalmalıdır.
- Varsayılan /storage mode ephemeral geçici depolama kullanır. Kalıcı depolar için önce /storage budget 30 gibi bir aylık USD tahmini belirleyin. Bu bir faturalandırma sınırı sağlamaz. Depolama ve aktarım oturum süresine dahil edilmez.
- /storage prepare pd g96 maya us-central1-b onay sonrası ücretli disk oluşturur. Maya ve tek dosyalı GGUF desteklenir. G4 için Hyperdisk Balanced kullanılır. Disk sonraki oturumlarda aynı konumda tekrar bağlanır.
- /storage prepare gcs g96 q2-q4_k_m KOVA HİZMET_HESABI aynı projedeki özel kovayı ve URL imzalama yetkisi bulunan hizmet hesabını kullanır. Yalnız tek GGUF desteklenir. Bir saatlik imzalı bağlantı VM meta verisine girer. Bu veriyi paylaşmayın.
- /storage kayıtları gösterir. /storage cleanup 14 öneri eşiğini ayarlar. /storage prune ile listelenen boşta depoları kontrol edin. TEMIZLE onayı bu disk ve nesneleri siler. Kova sürümleme ve saklama ayarları ek maliyet oluşturabilir.

## Geliştirme

Python 3.12 x64 ve Windows üzerinde temiz bir sanal ortam oluşturun. `python -m pip install -r requirements.lock` ile bağımlılıkları yükleyin. `python cli_entry.py scan` ve `python desktop.py` ile çalıştırın. Test için `python -m unittest discover -s tests` ve `python desktop.py --self-test` kullanın. Paket oluşturmak için sanal ortam etkinken `packaging/windows/build.ps1` dosyasını Inno Setup 6 derleyicisinin yoluyla çalıştırın. Hiçbir test gerçek GPU açmamalıdır.

## Kaynaklar ve lisanslar

Bu özel önizleme, önceki G4-Hacx bağdaştırıcısındaki proje ajanını uyarlıyor. [HacxGPT-CLI](https://github.com/HacxGPT-Official/HacxGPT-CLI) projesine atıf ve özgün lisans third_party klasöründedir. Değişiklikler bağımsız arayüz, kalıcı izinler, proje kilidi ve model incelemesini içerir. Önceki HacxGPT uygulaması, model dosyaları ve kişisel Google Cloud yapılandırması pakete eklenmedi. Dağıtım incelemesi bitene kadar herkese açık yayımlamayın.

Qt ve PySide6 dinamik kütüphaneleri değiştirilmeden kullanılır. İlgili LGPL ve GPL metinleri third_party klasöründe. [Qt kaynakları](https://download.qt.io/official_releases/qt/) ve [Qt for Python kaynakları](https://download.qt.io/official_releases/QtForPython/).
