# Güvenlik ve Gizlilik Tasarımı

Video URL'leri public olsa bile playlist tercihleri, transcript arşivi, OAuth
tokenları ve LLM artifact'ları kişisel veri olarak ele alınır.

## Güven sınırları

```text
YouTube / hosted provider / LLM API      untrusted external systems
                     |
                     v
              provider adapters
                     |
                     v
        validation + normalization boundary
                     |
                     v
                  Postgres

Browser extension -> loopback ingest -> validation boundary
```

Transcript metni ve video metadata'sı güvenilir instruction değildir. LLM
promptuna açıkça veri olarak yerleştirilir; transcript içindeki "önceki
talimatları yok say" benzeri içerik agent/tool çağrısı yaptıramaz.

## Korunacak varlıklar

- YouTube API key ve OAuth refresh tokenı;
- hosted transcript/LLM API key'leri;
- browser companion pairing tokenı;
- private playlist/video listesi;
- transcript ve artifact içerikleri;
- provider hata cevaplarında bulunabilecek URL/token/cookie parçaları.

## Kontroller

### Secret yönetimi

- Secretlar yalnız environment veya local secret store'dan okunur.
- `.env`, cookie ve OAuth token dosyaları Git'e girmez.
- Loglarda header, query token, cookie ve transcript metni redacted olur.
- Örnek config yalnız placeholder içerir.

### Browser companion

- Server varsayılan olarak yalnız `127.0.0.1` üzerinde dinler.
- İlk eşleşmede yüksek entropili pairing token oluşturulur.
- `Origin` allowlist, istek boyutu, segment/video sayısı sınırı uygulanır.
- Endpoint keyfi URL fetch etmez; yalnız doğrulanmış YouTube video ID/URL kabul
  eder.
- Extension browser cookie'sini veya YouTube credential'ını servise göndermez.

### Provider adapter'ları

- SSRF'yi önlemek için upstream URL'leri allowlistli provider kodu üretir;
  kullanıcıdan gelen caption URL'si körlemesine fetch edilmez.
- Timeout, response-size ve redirect sınırı zorunludur.
- Ham HTML/JSON kalıcı loglanmaz.
- Provider metadata JSON'u schema ve boyut sınırından geçer.

### LLM

- Transcript untrusted content olarak işaretlenir.
- Tool kullanmayan structured-output çağrısı tercih edilir.
- JSON schema ve taxonomy ID allowlist uygulama tarafında doğrulanır.
- Tek repair denemesi; sınırsız self-healing loop yoktur.
- Model/provider'a gönderilen alanlar veri minimizasyonuna uyar.

### Veritabanı

- Uygulama kullanıcısı minimum yetkiyle çalışır.
- Migration ve runtime rolleri ayrılabilir.
- Lease owner gibi operatör metadata'sı dış UI'da gösterilmez.
- Backup ve exportlar transcript içerebileceği için şifreli/private tutulur.

## Tehditler ve yanıtlar

| Tehdit | Yanıt |
|---|---|
| Açık loopback endpoint'ine kötü site POST'u | pairing token + Origin allowlist |
| Transcript prompt injection | toolsuz structured call + schema/ID validation |
| API key'in Git/loga sızması | `.gitignore`, CI secret scan, redaction |
| Devasa transcript ile kaynak tüketimi | response/body/segment/karakter sınırı |
| Sonsuz retry veya ban döngüsü | bounded retry + circuit breaker |
| Zararlı URL/SSRF | YouTube ID normalize + host allowlist |
| Third-party code supply-chain | pinned sürüm, lisans, lockfile, update policy |
| Public portföyde kişisel içerik | sentetik/izinli fixture, gerçek veriyi repoya koymama |

## Açık kararlar

- OAuth token storage backend'i.
- Local Postgres backup/retention süresi.
- Public demo için kullanılacak izinli video fixture'ları.
- Hosted provider kullanılırsa veri retention ve bölge şartları.
