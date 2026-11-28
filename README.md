# tamo (Film Sahnesi)

Trendyol organik hit / sıralama takip aracı — CustomTkinter masaüstü GUI (`gui_app.py`) ve isteğe bağlı web panel (`web_app.py`).

## Kurulum

**Windows**
```bat
setup.bat
```

**macOS**
```bash
cd tamo
./setup.sh
```
veya Finder'da `setup.command` dosyasına çift tıklayın.

## Çalıştırma

**GUI (Film Sahnesi)**
```bash
./baslat.sh
```
veya `baslat.command` / `baslat.bat`

**Web panel**
```bash
./web_baslat.sh
```

## Yapılandırma

| Dosya | Açıklama |
|-------|----------|
| `~/Downloads/tokens.txt` veya `hesaplar.txt` | `email:sifre:token` |
| `proxy.txt` veya Hesaplar → Proxy Kaydet | TRNDYL uyumlu proxy satırları |
| `sahne_config.toml` | Genel ayarlar |
| `web_config.json` | Web panel (örnek: `web_config.json.example`) |

## Gereksinimler

- Python 3.11+
- Chrome
- `pip install -r requirements.txt`
- `playwright install chromium`

## GitHub’a yükleme (yerel)

Terminalde bir kez giriş:
```bash
gh auth login -h github.com
```

Sonra proje kökünden:
```bash
./scripts/publish_tamo_github.sh
```