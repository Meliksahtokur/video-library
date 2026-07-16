# Taksonomi ve LLM Kontratı

## 0. İki katmanlı sınıflandırma

Sınıflandırma iki ayrı katmandır ve karıştırılmaz:

1. **Yayıncı katmanı (deterministik, LLM'siz):** kanal/yayıncı bilgisi video
   metadata'sından gelir (`videos` tablosundaki kanal kimliği). Kütüphane her
   zaman yayıncıya göre filtrelenebilir; bu katman için LLM çağrısı, taksonomi
   node'u veya governance gerekmez ve maliyeti sıfırdır.
2. **İçerik katmanı (LLM, kontrollü):** aşağıdaki eksenler + açık uçlu
   entity/keyword'ler. Yalnız bu katman LLM çıktısıdır ve allowlist/proposal
   kurallarına tabidir.

Aynı sorgu iki katmanı birleştirebilir: "X kanalındaki, `AI > Agents` konulu,
ileri seviye videolar".

## 1. Eksenler (içerik katmanı)

Taksonomi tek bir kategori alanına sıkıştırılmaz. Her video aşağıdaki bağımsız
eksenlerde sınıflandırılır:

| Eksen | Tür | İlk örnekler |
|---|---|---|
| Konu ağacı | hiyerarşik, multi-label | `AI > Agents > Orchestration` |
| İçerik türü | kontrollü enum | tutorial, konuşma, inceleme, haber, araştırma |
| Seviye | kontrollü enum | başlangıç, orta, ileri |
| Amaç | kontrollü multi-label | öğrenme, uygulama, referans, karar verme |
| Dil | kontrollü kod | BCP-47/ISO tabanlı dil kodu |
| Entity/keyword | açık uçlu | kişiler, ürünler, frameworkler |

Entity/keyword'ler taksonomi node'u değildir. Normalize edilebilir fakat her
yeni entity için governance kapısı açılmaz.

## 2. Kimlik ve sürümleme

- Her `taxonomy_node` değişmez bir ID ve okunabilir slug taşır.
- Parent değişimi veya rename ID'yi bozmaz.
- Her enrichment artifact'ı kullandığı `taxonomy_version`ı saklar.
- Node'lar silinmez; `active=false` ve gerekirse `replaced_by_id` ile emekliye
  ayrılır.
- LLM promptuna yalnız aktif ID, ad, kısa açıklama ve gerekli parent yolu verilir.

## 3. LLM kuralı

LLM yalnız verilen mevcut category ID'lerinden seçim yapabilir. Serbest metin
kategori kabul edilmez. İçerik hiçbir node'a uymuyorsa doğrudan node yaratmaz;
`taxonomy_proposals` üretir.

Örnek sadeleştirilmiş çıktı:

```json
{
  "summary_short": "...",
  "summary_detailed": "...",
  "topic_node_ids": ["topic_ai_agents_orchestration"],
  "content_type_id": "content_tutorial",
  "level_id": "level_intermediate",
  "purpose_ids": ["purpose_learning", "purpose_application"],
  "language": "tr",
  "entities": [
    {"kind": "framework", "name": "LangGraph"}
  ],
  "keywords": ["multi-agent", "durable execution"],
  "taxonomy_proposals": [],
  "evidence": [
    {"start_ms": 92000, "end_ms": 118000, "claim": "..."}
  ]
}
```

Uygulama şu doğrulamaları deterministik yapar:

- tüm ID'ler gönderilen allowlistte mi;
- tekil eksenlerde tam bir seçim var mı;
- timestamp'ler transcript aralığında mı;
- enum, uzunluk ve adet sınırları geçerli mi;
- proposal mevcut node'un yalnız yazım varyantı mı.

Geçersiz çıktı en fazla bir repair çağrısı alır; sonsuz LLM retry yapılmaz.

## 4. Proposal kuyruğu

Bir proposal en az şu alanları taşır:

- önerilen ad ve parent ID;
- kısa kapsam tanımı;
- video ID ve timestamp kanıtları;
- model/prompt/taxonomy sürümü;
- benzer mevcut node ID'leri;
- occurrence count ve farklı video sayısı;
- durum: `pending | accepted | merged | rejected`.

Aynı normalize ad + parent için proposal'lar birleştirilir. 20-30 güçlü öneri
biriktiğinde insan veya daha güçlü bir model toplu review yapar. Tek video yeni
kategori açamaz.

## 5. V1 bootstrap

1. Farklı playlist ve içerik türlerinden 30-50 temsilî video seç.
2. Transcriptleri al ve standart özet artifact'larını üret.
3. Güçlü modele yalnız bu örneklerden hiyerarşi önerisi yaptır.
4. İnsan; node kapsamlarını, aşırı ince dalları ve çakışan eksenleri düzenler.
5. ID'leri ata, test fixture'ları oluştur ve `taxonomy_version=v1` olarak
   dondur.
6. Sonraki değişiklikleri proposal batch'i ve sürümlü migration ile yap.

V1'in amacı kusursuz ontoloji değil; istikrarlı filtreleme ve düşük model
serbestliğidir.
