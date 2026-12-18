# SPEC-025 Georgian review output — pilot 2026-11

- Input: `reports/pilot-2026-11/ka-review-input.md` (commit `09846e8`).
- Edited in Claude with `georgian-postedit` (text translated from English) and checked with `georgian-grammar`.
- No text in this file was written from scratch in Georgian, so `georgian-text-generation-skill` was not needed. It will be used for `findings.ka.md`.
- Status: **approved by George on 2026-12-18.** He accepted all of §1–§2 and all four proposals in §3: the KA decimal comma, the outlet names as written, the footer as written, and both EN changes. `ka_review.json` is still **not** recorded. It is recorded only after `findings.ka.md` exists and has been reviewed.

Rules for the agent when applying:
- Replace the `ka` value of each key below exactly as written.
- Keep `{placeholders}` unchanged.
- Keys not listed keep their current value. That means all the `csv.*` column names, which stay machine-readable English, except the two listed below.

## 1. String table — new KA values

| Key | New KA |
|---|---|
| `title` | ქართული ტელეარხების ვებგვერდების დღის წესრიგი — 2026 წლის ნოემბერი (საპილოტე ანგარიში) |
| `scope` | ანგარიში აღწერს, რას აქვეყნებდა ექვსი ქართული ტელეარხის ვებგვერდი {window_start}–{window_end} პერიოდში. მედიასაშუალებები ორ ბანაკად არის დაყოფილი: {pro_full} და {opp_full}. ეს დაყოფა პროექტის შეფასებას ეფუძნება (D-048). |
| `h_findings` | ძირითადი მიგნებები |
| `h_monitored` | რას მოიცავს მონიტორინგი |
| `h_agenda` | დღის წესრიგი |
| `h_camps` | სად განსხვავდება ბანაკები |
| `h_timeline` | როდის მიაღწია თემებმა პიკს |
| `h_examples` | სათაურების მაგალითები |
| `h_limits` | როგორ წავიკითხოთ ანგარიში: შეზღუდვები |
| `h_annex` | მეთოდოლოგიური დანართი |
| `camp.pro.full` | მედიასაშუალებები, რომლებსაც პროექტი პროსამთავრობოდ მიიჩნევს |
| `camp.opp.full` | მედიასაშუალებები, რომლებსაც პროექტი ოპოზიციურად მიიჩნევს |
| `camp.pro` | პროსამთავრობო |
| `camp.opp` | ოპოზიციური |
| `outlet.imedi` | იმედი |
| `outlet.rustavi2` | რუსთავი 2 |
| `outlet.postv` | POSTV |
| `outlet.gpb` | საზოგადოებრივი მაუწყებელი (პირველი არხი) |
| `outlet.tvpirveli` | ტვ პირველი |
| `outlet.formula` | ფორმულა |
| `col.rank` | ადგილი |
| `col.topic` | თემა |
| `col.pooled` | საერთო წილი P(t) |
| `col.n` | n |
| `col.outlet` | მედიასაშუალება |
| `col.camp` | ბანაკი |
| `col.collected` | შეგროვებული |
| `col.with_text` | ტექსტიანი |
| `col.modelled` | მოდელში შესული |
| `col.with_text_share` | ტექსტიანების წილი |
| `col.exclusion` | გამორიცხვის მიზეზი |
| `col.pro_share` | S(t,pro) |
| `col.opp_share` | S(t,opp) |
| `col.gap` | სხვაობა (პ.პ.) |
| `col.ratio` | თანაფარდობა |
| `col.split` | შიდა სხვაობა |
| `monitored.excluded` | სისრულისთვის მოცემულია, თუმცა არცერთ მაჩვენებელში არ შედის: {sources}. |
| `exclusion.not_tv` | არ არის ტელეარხი |
| `agenda.note` | P(t) არის თემის წილი ექვსივე ტელეარხის ყველა პუბლიკაციაში. შემაჯამებელი სტრიქონებით ცხრილის ჯამი 100 %-ს აღწევს. |
| `totals.other` | სხვა თემები ({n}) |
| `totals.not_assigned` | არცერთ თემას არ მიეკუთვნება |
| `camps.note` | ბანაკის წილი ამ ბანაკის მედიასაშუალებების წილების მარტივი (შეუწონავი) საშუალოა: თითოეულ მედიასაშუალებას თანაბარი წონა აქვს. |
| `camps.positive` | ყველაზე დიდი სხვაობა: პროსამთავრობო ბანაკის წილი მეტია |
| `camps.negative` | ყველაზე დიდი სხვაობა: ოპოზიციური ბანაკის წილი მეტია |
| `highlights.empty` | ამ მიმართულებით თემა არ გამოვლინდა. |
| `camp.only_pro` | მხოლოდ პროსამთავრობო არხებში |
| `camp.only_opp` | მხოლოდ ოპოზიციურ არხებში |
| `split.yes` | შიდა სხვაობა: ორი ოპოზიციური არხი ერთმანეთისგან განსხვავდება |
| `split.no` | შიდა სხვაობა არ არის |
| `timeline.caption` | ბანაკების პუბლიკაციების რაოდენობა განსხვავებულია, ამიტომ გრაფიკები თემის დინამიკას აჩვენებს დროში და არა მის მოცულობას. ჰორიზონტალური ღერძი საერთოა: {window_start}–{window_end}. |
| `examples.note` | სათაურების მაგალითები შეირჩა ანალიზის შენახული ვექტორების მიხედვით, მხოლოდ ექვსი ტელეარხის პუბლიკაციებიდან, და მოცემულია გამოქვეყნებული სახით. |
| `examples.original` | ორიგინალი ტექსტი |
| `examples.item` | {outlet}, {date} |
| `limits.websites` | წყარო ტელეარხების ვებგვერდებია და არა სატელევიზიო ეთერი; ანგარიშის არცერთი მაჩვენებელი საეთერო დროს არ ზომავს. |
| `limits.outlier` | ექვსი ტელეარხის მოდელში შესული პუბლიკაციების {share} არცერთ თემას არ მიეკუთვნა. |
| `limits.named` | {n} დასახელებულ თემაზე ექვსი ტელეარხის მოდელში შესული პუბლიკაციების {share} მოდის. |
| `limits.verified` | {total} თემიდან ხელით შემოწმდა მხოლოდ {n} (G3). |
| `limits.leanings` | მედიასაშუალებების ბანაკებად დაყოფა პროექტის კლასიფიკაციას ეფუძნება (D-048). |
| `limits.opp_formula` | ოპოზიციურ ბანაკში {n} მედიასაშუალებაა. „ფორმულა“ ყველაზე მცირე მოცულობისაა: შეგროვდა {stored} პუბლიკაცია, მათგან ტექსტიანია {with_text}. |
| `limits.imedi_gap` | „იმედის“ მონაცემებში {first}–{last} პერიოდი არ არის: ამ დღეებით დათარიღებული პუბლიკაცია არ შეგროვდა. |
| `limits.postv_body` | POSTV-ის პუბლიკაციებიდან ტექსტიანია {share}. |
| `limits.labels` | თემების სახელწოდებები ადამიანმა გადაამოწმა: მოდელის მიერ შემოთავაზებული {n} სახელწოდებიდან {k} ფაქტობრივად მცდარი აღმოჩნდა (D-062). |
| `limits.georgian` | ანგარიშის ქართული ტექსტი რედაქტირებულია ქართული ენის სპეციალური ინსტრუმენტებით და გადამოწმებულია ავტორის მიერ (FR-11a). |
| `limits.counts` | მაჩვენებლები პუბლიკაციების რაოდენობას ეფუძნება, ამიტომ რამდენიმე მედიასაშუალებაში გამეორებული განცხადება თითოეულ მათგანში ცალკე ითვლება. |
| `annex.pipeline` | მონაცემები გროვდება ტელეარხების ვებგვერდებიდან; ანალიზში შედის მხოლოდ ტექსტიანი პუბლიკაციები. ტექსტი სუფთავდება a5-v3 წესით, თითოეული პუბლიკაცია ვექტორულ წარმოდგენად გარდაიქმნება, საანალიზო პერიოდის პუბლიკაციები BERTopic-ით ჯგუფდება და თითოეული მათგანი ან რომელიმე თემას მიეკუთვნება, ან თემის გარეშე რჩება. თემების სახელწოდებები მოდელმა შემოგვთავაზა, ადამიანმა კი გადაამოწმა. ანგარიში შენახულ ანალიზს მისი იდენტიფიკატორით კითხულობს და მოდელს აღარ მიმართავს. |
| `annex.run` | ანალიზის იდენტიფიკატორი: {run_id} (წაკითხულია იდენტიფიკატორით და არა როგორც უახლესი). |
| `annex.method` | მეთოდის ვერსია: {method_version}. |
| `annex.cleaning` | ტექსტის გასუფთავების წესი: {rule}; შაბლონური ფრაზების ფიქსირებული სია: {path} (sha256 {sha}). |
| `annex.decisions` | მითითებული გადაწყვეტილებები: D-048, D-053, D-055, D-057, D-059, D-062, D-064. |
| `annex.reproduce` | ანგარიშის ხელახლა მისაღებად: {command} |
| `footer.template` | ანალიზი {run8} · პერიოდი {start}–{end} · მომზადდა {date} · commit {sha7} · პროექტი Atlas — ილია ჭავჭავაძის ცენტრი |
| `draft.banner` | სამუშაო ვერსია — არ ვრცელდება / DRAFT — not for circulation |
| `ka_banner.not_reviewed` | ქართული ტექსტი ჯერ არ არის გადამოწმებული / Georgian text not yet reviewed |
| `ka_banner.changed` | ქართული ტექსტი შეიცვალა გადამოწმების შემდეგ / Georgian text changed since review |
| `csv.other_topics` | სხვა თემები |
| `csv.not_assigned` | არცერთ თემას არ მიეკუთვნება |

The three banners are bilingual on purpose. E6, E21 and E21c assert the English phrase, so they keep passing without a test change.

## 2. Topic labels — corrections to `label_ka`

These go through `gtaf agenda-labels review` as new dated rows (FR-11a). `label_en` is unchanged.

| Topic | Current `label_ka` | New `label_ka` | Why |
|---|---|---|---|
| 2 | საქართველო-ევროკავშირის ურთიერთობები | საქართველოსა და ევროკავშირის ურთიერთობები | The hyphenated compound is a calque; the coordinated genitive is the natural form |
| 5 | ჩინეთ-საქართველოს ურთიერთობები | საქართველოსა და ჩინეთის ურთიერთობები | same |
| 3 | რუსეთ-საქართველოს ურთიერთობები და დიალოგი მინსკში | საქართველოსა და რუსეთის ურთიერთობები და დიალოგი მინსკში | same |
| 6 | საქართველო-აზერბაიჯანის ურთიერთობები | საქართველოსა და აზერბაიჯანის ურთიერთობები | same |
| 20 | ირან-აშშ დაძაბულობა | დაძაბულობა ირანსა და აშშ-ს შორის | same; `შორის` takes the dative |
| 10 | ნარკოტიკული საშუალების უკანონო ბრუნვა | ნარკოტიკული საშუალებების უკანონო ბრუნვა | plural, as in the attested legal term |
| 16 | ცოტნე ივანიშვილი და ჰონგ-კონგის უნივერსიტეტი | ცოტნე ივანიშვილი და ჰონგკონგის უნივერსიტეტი | Hong Kong is written as one word |

The other 13 labels are correct as they stand.

## 3. Questions for George (not applied)

1. **Decimal comma.** Standard Georgian writes `33,8 %`, but the KA report prints `33.8 %`. Changing this is a code change, a KA number format in the presentation layer, so it needs your word. Recommendation: yes, KA uses a comma. The CSVs keep the period.
2. **Outlet names.** Check these:
   - `ტვ პირველი` against `TV პირველი` or just `პირველი`;
   - `POSTV` kept in Latin script;
   - GPB as `საზოგადოებრივი მაუწყებელი (პირველი არხი)`.
3. **Footer.** `პროექტი Atlas — ილია ჭავჭავაძის ცენტრი`: should it be the Center's full official Georgian name? Should the project name be in Latin script, or `„ატლასი“`?
4. **EN text, suggested to match** (outside FR-11a):
   - `limits.georgian`: "The Georgian text was edited with dedicated Georgian-language tools and checked by the author (FR-11a)." The current "George's Georgian skills" reads oddly to an outside reader.
   - `camps.positive` / `camps.negative`: "Largest gaps: pro-government share higher" / "…opposition-leaning share higher". This is clearer than "positive/negative".
