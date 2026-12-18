# Web body extraction — the FR-14 measurement (SPEC-023)

`extract_body` changed on 2026-12-05 (SPEC-023 FR-7). This document is the measurement George asked for as the
condition of approving that change: **the no-body rate per source, on the same 25 publications per source,
before and after**, plus the length distribution the change is argued from.

Reproduce with:

```powershell
.\.venv\Scripts\python.exe scripts\fr14_measure.py --fetch --before-commit c14826e
.\.venv\Scripts\python.exe scripts\fr14_measure.py          # re-measure the saved HTML, no network
```

## 1. Method

- **Sample (FR-14.1).** The first **25 uncached** publications per source in `list_publication_urls` order —
  oldest publication first, ties broken by `publication_id`. The ids are listed in §4, so "the same 25" is
  checkable rather than asserted. A source with fewer than 25 uncached publications contributes what it has.
- **One fetch, saved (FR-14.2).** Each page was requested **once** at the 2 s floor with `robots.txt` honoured,
  and the HTML was written to `data/fr14-sample/<source>/<publication_id>.html` (git-ignored, 15 MB). Both
  columns read that same saved HTML, so a page edited between the two measurements cannot be mistaken for an
  extractor effect.
- **Two extractors (FR-14.4).** The "before" column is `src/gtaf/domain/web.py` **as it stood at commit
  `c14826e`** ("docs(spec): approve SPEC-023 (George)"), loaded from git by `scripts/fr14_measure.py` — the code
  that actually produced the 333 bodies cached on 2026-12-05, not a re-typed copy. The "after" column is the
  working tree, `EXTRACTOR_VERSION = 2`.
- **Nothing written.** No database row, no cache file, no report: the script prints counts and the ids.

## 2. Result

| Source | before (v1, `c14826e`) | after (v2, working tree) | body chars after: q1 / median / q3 |
|---|---|---|---|
| formula | **8/25** | **3/25** | 791 / 1126 / 1674 |
| gpb | **9/25** | **0/25** | 1080 / 1355 / 2017 |
| imedi | **12/25** | **11/25** | 758 / 1416 / 1850 |
| netgazeti | **1/1** | **0/1** | 5377 / 5377 / 5377 |
| postv | **9/25** | **0/25** | 802 / 1394 / 1978 |
| tvpirveli | **0/25** | **0/25** | 937 / 1425 / 1783 |

Read as it stands:

- **GPB and POSTV go from 9 to 0 pages without a body.** Their article pages carry a lead sentence containing
  "ასევე" — the word the old teaser rule read as "another story starts here" *before* keeping any paragraph.
  That single defect explains every no-body page in those two samples.
- **Formula 8 → 3.** Five pages carried the marker inside their lead; three still yield nothing and are pages
  whose prose the extractor cannot identify at all (no container match, no paragraph over 60 characters).
- **Imedi 12 → 11.** Imedi's card-only pages are the least structured of the six; one page improved and eleven
  still carry no prose the extractor recognises. That is a property of the outlet's pages as served today, not
  of the change, and it is reported rather than argued away.
- **Netgazeti 1 → 0**, on a sample of one: the only uncached Netgazeti publication had a lead the old rule cut.
  One page is not a rate.
- **TV Pirveli 0 → 0.** Its pages were already fully readable; the change does nothing for it and nothing
  against it.

**These are not the 2026-12-05 batch numbers, and they must not be compared with them.** The baseline in
SPEC-023 §8.4 (Imedi 7/25, POSTV 8/25, GPB 5/25, Formula 5/25, TV Pirveli 0/25) came from the *second batch of
25* that the body pass happened to read, and those 50 publications are now cached — so the first 25 *uncached*
rows are different publications. The two figures measure the same rule on different rows; neither is the
other's before-column. This document's before/after pair is the comparison the decision rests on, because both
columns read identical HTML.

## 3. What changed in v2, and why length is reported beside the rate

Two rules changed, both in `src/gtaf/domain/web.py`:

1. **The related-block break fires on position, not presence.** A paragraph ends the article only when it
   *opens* with a marker ("მსგავსი", "ასევე", "read also" …) **and** is short enough to be a label (≤ 200
   characters), **and** at least one prose paragraph of the article is already kept. Before, any paragraph
   *containing* a marker broke extraction — which is why a lead sentence reading "… და ასევე გეგმავს …" emptied
   the page.
2. **Rustavi 2's containers are searched.** `id="nw_txt"` and `itemprop="articleBody"` join the class-based
   container list, so extraction starts at the article instead of scanning the whole page. (Measured impact on
   the sample: none of the six sampled sources is Rustavi 2 — its 16 stored publications are all cached, so the
   walk is where this rule will show up, not here.)

The length columns exist because FR-7 argues a *rate* alone cannot distinguish "this outlet has no text" from
"this outlet's items are short videos": a page with 146 characters of prose is neither a no-body page nor a
1,500-character article. The quartiles above are nearest-rank on the sorted body lengths, so a reader can
reproduce them by sorting the same list.

## 4. Not measured

- **Rustavi 2** — 16 stored publications, all 16 already cached, so there is no uncached row to sample. Its
  pages are measured by the walk (SPEC-023 FR-7's 11-page probe: 10 of 11 carried prose) and by the yield
  column, not here.
- **Publika** (1 stored publication, cached) and **Civil.ge** (no stored publication): no sample.
- **One Netgazeti page answered 404** at fetch time (`https://netgazeti.ge/commercial/823863/`), so it is not in
  the sample: a page the site no longer serves cannot carry an extractor effect, and counting it as "no body"
  would attribute a deletion to the code.

## 5. Offline fixtures

Five of the pages the change fixed are committed under `tests/fixtures/web/fr14/` — one each from Formula, GPB,
Imedi, Netgazeti and POSTV, chosen as the smallest page per source that the pre-change extractor read as empty
and the current one reads as prose. `tests/test_body_eval.py::test_fr14_pages_the_change_fixed_still_yield_text`
asserts they still yield a body, so a future extractor edit that re-breaks them fails a test rather than a run.

## 6. The pinned sample — ids measured (FR-14.1)

Publication ids as `publications.publication_id`; look one up with
`select source_id, url from publications where publication_id = '<id>'`.

| Source | Pages | Publication ids |
|---|---|---|
| formula | 25 | `0100c199dd7c769c24c68b6dccb3e228`, `145c0ad0fdb0afef5f42d56e651394e3`, `167f24bc65ed246c35e991eb49dc24b3`, `1df40d564ffd663fd1ef8d9d9fa40426`, `2238682ac14e119b740ed020c8ecdd1d`, `24e26545fc02f3c22f9de9f5070736c7`, `26d077312e241e4e6057d5857fc3e2cc`, `337df75f3b6320e13051d2b40b01b399`, `6d266e653977a7132638f0ea26ed74a7`, `6ddf464c235257005125df42b83e5645`, `71b3d8056d20f90846981858652e7344`, `7667473644e8bc0d8ba4c6ad4d3e957b`, `8123bb228d7aa0a196515085ce25c573`, `8f43b3c3e3205b44be40d6002026ad55`, `916f07275db733c8ee3da5d27485e7eb`, `b3448001facf98ab95752dc9c112aeee`, `b444fe77ee4329af62e0b1e4b6578625`, `d3ec0bc85e5580a2d9f418197295a0a7`, `d685a7b62365f3779077887c2d6aabb7`, `e5a4c1d0b75051351328fc33c24d5472`, `e8b452b3afd985d261ae0006c77a7739`, `ea20c46dd94541ee670abb4c5571fc4d`, `ed23033eed5cb0d35d6564e626a70fe5`, `f2a93e33a686281b21984f5df6d124e6`, `fb275c41c9a56ffc0bdfb56d348b960a` |
| gpb | 25 | `01f8ed5de87553e8066a2fcd746591ec`, `041ca520eb035709c919fa2f7eb37d25`, `08ea79dcc37b9357ac4650e7912a5556`, `0cdde6975a0e67060388eda8204c0be1`, `0dc7d15e4fe05563f7fc3edb82c8ea02`, `18ef8aadbbc123339afefccd92771704`, `1dcc692ae751c662ef797c006c61f268`, `2cb1f907be0bc88f1b2a9fcad5f6b1c2`, `3f9246119e14a5854801a4a4dbb33bd8`, `4e109bc862ff73b9a37b37af5c9ddc28`, `5011b2e3aeb6681fe1bdbef8a9572529`, `549248d08613717ceaa7d06b5828ae18`, `63595e1752405e7ab4773ee59ac5c18d`, `6b8b6d04b7a58de3762dcfa33caf3f28`, `9ed4c67ace5de2e8e3cab09462ec6755`, `a71a84d4ed87f0374c01b8e59da63baa`, `a733c3b072c622b7f35636ef3cbceb8e`, `b04ae5237c1fea9917dd81d1c21029ef`, `b2aa8789441c1b7402c7531ffe20cb00`, `c1456d0612b0409b01d2c4a77716b090`, `ca32aad168e7b4cee6dd5736f5ce4bed`, `d18fefe039a48425ca697c7de42d15a9`, `e5e7bc80cfa403da623b5340b1e90647`, `e98fe88be54a20510cd5f82025bf45c7`, `eca5ac08553e3cbddccfe421cb068935` |
| imedi | 25 | `0b0297af3e6c71e286179b6188778376`, `0dc124663780d473571fbaf9d7fc6bc9`, `1d3f97cf8c7162822e7a023c13cd871a`, `21d48bd093cfdb45b20819470acf5090`, `22a2afeced02f05bd32f49163a49397a`, `24c0dfae175c48af5e9ae0c584fc74ad`, `267e94c5056d8e68bd68b2b168413fed`, `26e01c60a80f1122c470eb7e7d87b30d`, `27ae56019f2c1e1886041e99b1e098f8`, `2e3b0448ecda185a293795de9e7c65e9`, `503cf93efe38653eca1d052256938c2b`, `53086ca54e31b05ef266680c50d6f27f`, `54eba28432ae756c097b09d0bdede1a3`, `55333fe83b9395e9428460f0ac064739`, `5e69c6169cb2768a7a4c7b524826f78b`, `74cf58f0849fd7a683275c265ba9b188`, `7a33ee522a3f1835899f43bdc2fabd5f`, `8b034e9ab0f7933198c842a77f68f282`, `a5750c4835345e55e66070104dde599b`, `a5fa00b9e0c884db5e70092e52b7c55e`, `c208594175b55a922b8ef2318f7de505`, `c651762876630b1da35124b06432e7a0`, `dc885f7532bb3c8d557f17d836c220f2`, `df24bc945850c546354b35f3686a77e1`, `e2d078b29f23d01deef745ebd71862a6` |
| netgazeti | 1 | `8d75b67bc4e5599a4d18597c1e271611` |
| postv | 25 | `07be0b6669e26c9261f2420449816eb0`, `0bcb712c9bf81338148ff5602abef995`, `104e80b35cf26fddc3ce8f4fb342fd06`, `2460e2db050655d7af96123a6630d285`, `29b1f12a1ead359fbda4e5c6587790ce`, `29d674343bbcd35ed7454e6bbd235255`, `4d09a4c18b225d0d0f081e04ebe432fa`, `5e539c5661759879c744ee95a3780f21`, `5f60bf33f45c66b1f71189c2b01f9b3f`, `61a8b6ea668812822789afdf58ae2e5e`, `62bc62a15f508d63c41b75b31d23f806`, `6550ef0a4f6eebf20fe5069705493e63`, `6a48275f7c25144b7bd363db7db9aed2`, `6cb777168bf77330ff728f9fd7108dc7`, `83adab1aecc2f0dab9dcae8ed2218bec`, `9191dcb805fb38d8edb1d61c3f99cebc`, `94093e0e4e5d388df5ab85ca967b2c99`, `a5570e4c8cacb4d7f2f995c70a540ab1`, `b7319336b93173f27d9ec8c1b9861f77`, `b78f2de9ffbdc0bc7ffd071ef917893c`, `c18b39cac7720ad1f48d012c2fd1ff7b`, `ccadd4507b5c174e637fe61b08dcd5de`, `d7c3c1e29fe97b3f56092ecf9983bc2b`, `dd093a9cd92a11faee181430fb42bdc3`, `f679b37ee323a6a3287206e69196f056` |
| tvpirveli | 25 | `06b8c50d368e11bdc0284d74bb84f26d`, `06f0fba1242fb86882e602616f592aac`, `07355f89decdd1f528f51153531ca4dd`, `07508e5f47de57e848561c056dd9f665`, `08031b130ce5a8c3c75cf68a6d9ff812`, `084118bb27a77ed8652e4dc839bde04a`, `08dfdcaa29cf72862de2332d960cf904`, `0961bec29fb656e65dc83f4ac50fe6b2`, `09770a2a46856d0c418d2ae8df104671`, `09cc7849e53d15883188d631e4e67f4d`, `0a0a66dc93a3d87f234067d126283f49`, `0a10688b34b94c03ea8cd093a68b7e9a`, `0a38a56026102d57a07e06031ba904a3`, `0a483c357f9460723266bb25337f77c3`, `0a91f86cf8bfe217286b39bc8b6403c8`, `0abbb2ec7f191e44972e009492af63f2`, `0af2b5b391506f0cc6cfab9d645e3eb2`, `0b3e7f8ce53471608e7f95f212f0888d`, `0bf6e16b7e057badd8f4ed7f133bd028`, `0ccb744cdfb073946e20e8a9e1c83f32`, `0d59daeb9d9cf112379cce29db524bc4`, `0d64652a0143ce783b96305c6aa6ebce`, `0d88c7727ac14fb5073f7ed55b2dcb19`, `0e1926a6b89e93ed9617ba4852e0a48b`, `0e37c6c67ed0d8fdfb492ce04c121a97` |
