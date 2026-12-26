# GCodeUltra’ya Katkı Rehberi

GCodeUltra ücretsiz ve ticari olmayan bir Windows topluluk projesidir. Katkılarınızı bekliyoruz.

## Geliştirme Ortamı

1. Windows x64 üzerinde Python 3.12 sanal ortamı oluşturun:
   ```powershell
   python -m venv .venv
   .\.venv\Scripts\Activate.ps1
   python -m pip install -r requirements.lock
   ```
2. Tüm birim testlerini çalıştırın:
   ```powershell
   $env:PYTHONPATH = "src"
   python -X utf8 -m unittest discover -s tests -v
   ```
3. Masaüstü duman testlerini çalıştırın:
   ```powershell
   python desktop.py --self-test
   python tests/smoke_gui.py
   python tests/workspace_smoke.py
   ```

## Katkı Kuralları

- **Hiçbir otomatik test gerçek ücretli Google Cloud kaynağı veya GPU açmamalıdır.** Tüm bulut ve model testleri sahte/yerel taklitlerle (mock) yazılmalıdır.
- Kişisel hesap e-postası, fatura kimliği, proje kimliği, API anahtarı veya kullanıcı klasör yolu içeren değişiklikler kabul edilmez.
- Yeni bir üçüncü taraf bağımlılık eklerken lisans uyumluluğunu (`CC BY-NC-SA 4.0` / `LGPLv3`) doğrulayın ve lisans metnini `third_party/` klasörüne ekleyin.
- Çakışan kullanıcı düzenlemeleri Handsfree modunda bile otomatik ezilmemelidir.
