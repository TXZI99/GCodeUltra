# Kaldırma ve Bulut Kaynaklarını Temizleme Kılavuzu

> **Önemli:** GCodeUltra’yı Windows’tan kaldırmak, Google Cloud hesabınızda çalışan sanal makineleri (VM) veya kalıcı model depolarını (Cloud Storage / Persistent Disk) kendiliğinden silmez. Kaldırma öncesinde bulut kaynaklarınızı kontrol edin.

## 1. Kaldırma Öncesi Bulut Kontrolü

1. Açık GPU oturumunu kontrol edin ve kapatın:
   ```powershell
   gcu cloud session
   gcu cloud stop
   ```
2. Kalıcı model depolaması kullandıysanız kayıtlı depoları inceleyin:
   ```powershell
   gcu /storage
   ```
3. Google Cloud Console üzerinden **Compute Engine → VM instances**, **Compute Engine → Disks** ve **Cloud Storage → Buckets** ekranlarında ücret üreten kaynak kalmadığını doğrulayın.

## 2. Uygulamayı Kaldırma

- **Windows Ayarlar → Uygulamalar → Yüklü uygulamalar → GCodeUltra → Kaldır** adımını izleyin.
- Kaldırıcı, GCodeUltra kurulum dizinini ve yalnızca kendisinin eklediği `PATH` kaydını temizler.

## 3. Yerel Verileri Temizleme (İsteğe Bağlı)

Oturum geçmişi, proje hafızası, ayarlar ve önbellekler şu klasörde tutulur:
```text
%LOCALAPPDATA%\GCodeUltra
```
Bu klasörü silerseniz tüm yerel GCU ayarları ve oturum kayıtları kalıcı olarak kaldırılır. Proje dosyalarınız etkilenmez.
