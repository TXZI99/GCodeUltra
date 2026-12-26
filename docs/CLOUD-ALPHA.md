# 0.2.0-alpha doğrulama kaydı

- Windows üzerinde 25 otomatik test geçti. Masaüstü uygulaması yerel bir örnek projeyi taradı.
- Derlenmiş CLI, bağlı projenin Welcome credit tutarını ayrı Chrome profiliyle okudu. Bakiye üzerinde rezerv ve yeterli bakiye örnekleri doğru sonuç verdi. Önizleme kaynak oluşturmadı.
- Kurulum paketi ayrı bir test klasörüne açıldı. Sürüm ve masaüstü öz sınaması geçti. Kullanıcı PATH değeri değişmedi.
- Yeni hesap oluşturma, gerçek fatura bağlantısı değişikliği, ücretli sunucu oluşturma ve silme canlı denenmedi. Kredi kapsamı, GPU kotası, fiyat ve kapasite doğrulanmadı. Paket imzasızdır.

## 0.2.1-alpha

28 test geçti. Krediye göre süre, düşük bakiye engeli, erken kapanış ve bulut silme süresi sahte Compute istemcisiyle test edildi. Masaüstü süre seçimi, para birimi değişimi ve ayrı klasörde paket sınandı. Gerçek bakiye ile salt okunur önizleme çalıştı. Canlı GPU açılmadı.

## 0.2.2-alpha

32 test geçti. Otomatik Spot fiyatları iki bölgede canlı okundu. Ayrı klasöre açılan kurulumun masaüstü testi ve gerçek krediyle CLI önizlemesi geçti. Gerçek VM açılmadı.

## 0.2.3-alpha

35 test geçti. Paket ayrı klasörde çalıştırıldı. Gerçek kredi ve Google fiyatlarıyla 24 bölge ve 48 konum listelendi. Kapasite, kota, yeni tur, iptal, disk kalıntısı ve belirsiz yanıt senaryoları sahte istemciyle sınandı. Canlı VM oluşturulmadı.

## 0.2.4-alpha

39 otomatik test geçti. Araştırma modunda örnek proje, sohbet geçmişi, genel talimat filtresi, eksik bağlam, doğrudan kaynak ve araç yetkileri denetlendi. Model ve web yanıtları simüle edildi.

## 0.2.5-alpha

43 test geçti. Komutsuz otomatik araştırma, bağımlılık hatası, tekrar eden komut hatası, çevrimdışı istek ve araştırma sonrasında düzenleme, Python sözdizimi kontrolü ve geri alma sınandı. Model ve web yanıtları simüle edildi. Canlı GPU kullanılmadı.
Bağımsız canlı Chrome arama denemesinde Python belgeleri dahil üç kaynaktan metin okundu. Ayrı klasörde kurulum ve arayüz testi geçti.

## 0.3.0-alpha

47 otomatik test geçti. tests/workspace_smoke.py geçici profilde altı ekran, dokuz GPU, iki pencere boyutu, yerel tarama, çevrimdışı taslak, maliyet ve model seçimini denetler. Ekran görüntülerindeki tutarlar örnek veridir. Derlenmiş CLI ile herkese açık Hugging Face GGUF seçimi denendi. G4 96 GB ve L4 24 GB için gerçek hesap üzerinden salt okunur kredi ve toplu fiyat önizlemeleri alındı. Test sırasında Google fiyat API’si geçici olarak kota hatası verdi. Kurulum ayrı klasöre açıldı ve arayüz öz sınaması geçti. Gerçek VM, sürücü kurulumu, SSH ve model çıkarımı denenmedi. Kurulum dosyası imzasız.

## 0.3.1-alpha

47 otomatik test geçti. tests/wave_smoke.py ile hareket, fare, sayfa geçişleri, küçültme, hata, iptal, yeni sohbet ve yeniden boyutlandırma sınandı. Model yanıtı ve iptal durumları yerel olarak simüle edildi. Kurulum ayrı bir test klasöründe doğrulandı. GIF örnek bir sohbet gösterir.
