# 0.1.0-alpha doğrulama kaydı

Bu özel önizleme, kaynak klasörü ve kurulum dosyasının ilk yerel denemesidir. Herkese açık yayımlanmadı.

## Kanıtlar

- Windows ve Python 3.12 ortamında 12 birim ve entegrasyon testi. İzin, proje kilidi, oturum kurtarma, son düzenlemeyi geri alma, değişen dosyayı koruma, kredi hesaplama, model dosyalarını sınıflandırma ve çift inceleme dahil.
- Paketlenmiş masaüstü uygulamasından yerel CLI ile Türkçe proje taraması. Test, gerçek bir klasör ve bir örnek dosya oluşturur. Derlenmiş CLI ayrıca gerçek herkese açık Hugging Face üst verilerini okudu.
- Inno Setup paketi ayrı iki dizine Türkçe ve İngilizce kurulum seçenekleriyle açıldı. GCU_STAGE=yes deneme seçeneği PATH, kısayol ve kaldırıcı kaydını devre dışı bırakır. Normal kullanıcı kurulumu ve yükseltme henüz uçtan uca denenmedi.
- Model araç çağrıları, düzenleme, hata ve devam senaryoları yapay yanıtlarla sınandı. Canlı GPU açılmadı. Bulut API yetkileri, kredi kapsamı ve gerçek model performansı bu testlere dahil değildir.

## Sonraki teknik eşikler

1. Hesaba özel güncel promosyon bakiyesi için desteklenen veri kaynağını doğrula. Kimlik bilgilerini veya tarayıcı çerezlerini uygulama paketine ekleme. Kredi hesabı testi cloud oturumu açmaz.
2. Her yeni VM için ayrı maliyet onayı ve bulutta zorunlu süre sınırı uygula. Ayrı test projesinde ağ kaybı ve Spot kesintisini dene. Gerçek kaynak açmadan önce maliyet ve süre için onay al.
3. Bekleyen görevlerin iki pencerede anlık izlenmesini, güvenli iptal ve devir işlemini tamamla. Mevcut sürüm görev başına ayrı işlem ve Windows dosya kilidi kullanıyor. İki inceleme aynı metni ayrı model isteklerinde değerlendiriyor. İzole yazma ve üç yönlü birleştirme henüz yok.
4. Her sürümde bağımlılık lisanslarını, kaynak sağlama yükümlülüklerini, temiz Windows kurulumunu, imza ve kaldırma davranışını doğrula. İnceleme tamamlanmadan GitHub sürümü oluşturma.
