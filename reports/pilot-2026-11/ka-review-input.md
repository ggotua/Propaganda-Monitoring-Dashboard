# SPEC-025 Georgian review input — pilot 2026-11

Run: `8585f1fb18ae44a5b64c442bdea3a0e7`  
Window: 2026-11-01 to 2026-11-30  
Report folder: `reports/pilot-2026-11`

Edit only the Georgian (KA) text. EN is the source text; placeholders in braces stay as they are.
Outlet Georgian names are the six `outlet.*` keys in the string table below.

## String table (every `ka` key, in table order)

| Key | EN | KA |
|---|---|---|
| `title` | What Georgian TV channels' websites put on the agenda — November 2026 (pilot) | რას აქცევდა ქართული ტელეარხების ვებგვერდები დღის წესრიგში — 2026 წლის ნოემბერი (პილოტი) |
| `scope` | This report describes what the websites of six Georgian TV channels published between {window_start} and {window_end}. The two camps are {pro_full} and {opp_full}; the classification is the project's own judgement (D-048). | ეს ანგარიში აღწერს, თუ რას აქვეყნებდა ექვსი ქართული ტელეარხის ვებგვერდი {window_start} — {window_end} პერიოდში. ორი ბანაკია: {pro_full} და {opp_full}; კლასიფიკაცია პროექტის საკუთარი შეფასებაა (D-048). |
| `h_findings` | Key findings | მთავარი დასკვნები |
| `h_monitored` | What we monitored | რას ვაკვირდებოდით |
| `h_agenda` | The agenda | დღის წესრიგი |
| `h_camps` | Where the camps differ | სად განსხვავდება ბანაკები |
| `h_timeline` | When subjects peaked | როდის მწვერვალობდა თემები |
| `h_examples` | Example headlines | მაგალითი სათაურები |
| `h_limits` | How to read this / limits | როგორ უნდა წაიკითხოთ ეს / შეზღუდვები |
| `h_annex` | Method annex | მეთოდური დანართი |
| `camp.pro.full` | outlets the project classifies as pro-government | მედიასაშუალებები, რომლებსაც პროექტი მთავრობის მხარდამჭერებად კლასიფიცირებს |
| `camp.opp.full` | outlets the project classifies as opposition-leaning | მედიასაშუალებები, რომლებსაც პროექტი ოპოზიციურად კლასიფიცირებს |
| `camp.pro` | pro-government | მთავრობის მხარდამჭერი |
| `camp.opp` | opposition-leaning | ოპოზიციური |
| `outlet.imedi` | Imedi | იმედი |
| `outlet.rustavi2` | Rustavi 2 | რუსთავი 2 |
| `outlet.postv` | POSTV | POSTV |
| `outlet.gpb` | GPB (First Channel) | პირველი არხი |
| `outlet.tvpirveli` | TV Pirveli | TV პირველი |
| `outlet.formula` | Formula | ფორმულა |
| `col.rank` | rank | ადგილი |
| `col.topic` | topic | თემა |
| `col.pooled` | P(t) pooled | P(t) გაერთიანებული |
| `col.n` | n | n |
| `col.outlet` | outlet | მედიასაშუალება |
| `col.camp` | camp | ბანაკი |
| `col.collected` | collected | შეგროვებული |
| `col.with_text` | with text | ტექსტით |
| `col.modelled` | modelled | მოდელირებული |
| `col.with_text_share` | with-text share | ტექსტის წილი |
| `col.exclusion` | exclusion | გამორიცხვა |
| `col.pro_share` | S(t,pro) | S(t,pro) |
| `col.opp_share` | S(t,opp) | S(t,opp) |
| `col.gap` | gap (pp) | სხვაობა (პპ) |
| `col.ratio` | ratio | თანაფარდობა |
| `col.split` | split | გაყოფილი |
| `monitored.excluded` | Listed for completeness, never in a figure: {sources}. | სისრულისთვის ჩამოთვლილი, არც ერთ ციფრში არ შედის: {sources}. |
| `exclusion.not_tv` | not a TV outlet | არ არის ტელეარხი |
| `agenda.note` | P(t) is the pooled share over the six TV outlets; the totals rows close the table to 100.0 %. | P(t) არის გაერთიანებული წილი ექვსი ტელეარხის მიხედვით; ჯამის სტრიქონები ცხრილს 100.0 %-მდე აყვანს. |
| `totals.other` | other topics ({n}) | სხვა თემები ({n}) |
| `totals.not_assigned` | not assigned to any topic | არცერთ თემას არ მიეკუთვნა |
| `camps.note` | Camp share is the unweighted mean of the outlet shares; each outlet counts equally. | ბანაკის წილი მედიასაშუალებების წილების შეუწონავი საშუალოა; ყველა მედიასაშუალება თანაბრად ითვლება. |
| `camps.positive` | Largest positive gaps | ყველაზე დიდი დადებითი სხვაობები |
| `camps.negative` | Largest negative gaps | ყველაზე დიდი უარყოფითი სხვაობები |
| `highlights.empty` | No topic in this direction. | ამ მიმართულებით თემა არ არის. |
| `camp.only_pro` | pro-government outlets only | მხოლოდ მთავრობის მხარდამჭერები |
| `camp.only_opp` | opposition-leaning outlets only | მხოლოდ ოპოზიციური |
| `split.yes` | split: the two opposition-leaning outlets differ | გაყოფილია: ორი ოპოზიციური მედიასაშუალება განსხვავდება |
| `split.no` | not split | არ არის გაყოფილი |
| `timeline.caption` | The camps differ in volume, so the panels show timing, not size. Shared x-axis: {window_start} to {window_end}. | ბანაკები მოცულობით განსხვავდებიან, ამიტომ პანელები დროს აჩვენებენ და არა ზომას. საერთო ღერძი: {window_start} — {window_end}. |
| `examples.note` | Representative headlines are recomputed from the run's stored vectors over the six TV outlets and are shown as published. | მაგალითი სათაურები ხელახლა გამოითვლება რბენის შენახული ვექტორებიდან ექვსი ტელეარხის მიხედვით და ნაჩვენებია ისე, როგორც გამოქვეყნდა. |
| `examples.original` | original Georgian text | ორიგინალი ქართული ტექსტი |
| `examples.item` | {outlet}, {date} | {outlet}, {date} |
| `limits.websites` | The source is the channels' websites, not broadcast airtime; no figure here measures airtime. | წყარო არხების ვებგვერდებია და არა ეთერის დრო; არც ერთი ციფრი ეთერის დროს არ ზომავს. |
| `limits.outlier` | {share} of the six-outlet modelled publications are outliers, unassigned to any topic. | ექვსი ტელეარხის მოდელირებული პუბლიკაციების {share} არის გამოკვეთილი და არცერთ თემას არ მიეკუთვნა. |
| `limits.named` | {share} of the six-outlet modelled publications fall in the {n} named topics. | ექვსი ტელეარხის მოდელირებული პუბლიკაციების {share} {n} დასახელებულ თემაზე მოდის. |
| `limits.verified` | Only {n} of {total} topics were verified (G3). | ვერიფიცირდა მხოლოდ {n} თემა {total}-დან (G3). |
| `limits.leanings` | The camp labels are the project's own classification (D-048). | ბანაკების კუთვნილება პროექტის საკუთარი კლასიფიკაციაა (D-048). |
| `limits.opp_formula` | The opposition-leaning camp has {n} outlets, and Formula is the smallest: {stored} collected, {with_text} with text. | ოპოზიციურ ბანაკში {n} მედიასაშუალებაა და ყველაზე მცირეა ფორმულა: {stored} შეგროვებული, {with_text} ტექსტით. |
| `limits.imedi_gap` | Imedi is missing {first} to {last} — no publication in the window is dated there. | იმედს აკლია {first} — {last}: ამ დღეებში დათარიღებული პუბლიკაცია ფანჯარაში არ არის. |
| `limits.postv_body` | POSTV body coverage is {share}. | POSTV-ის ტექსტის დაფარვაა {share}. |
| `limits.labels` | Topic labels were reviewed by a person, and the model mislabelled {k} of {n} (D-062). | თემების სახელები ადამიანმა გადაამოწმა; მოდელმა {n}-დან {k} არასწორად დაარქვა (D-062). |
| `limits.georgian` | The Georgian text was checked with George's Georgian skills (FR-11a). | ქართული ტექსტი შემოწმდა გიორგის ქართული უნარებით (FR-11a). |
| `limits.counts` | Counts measure publications, so a statement repeated across outlets counts once per outlet. | ციფრები პუბლიკაციებს ზომავს, ამიტომ რამდენიმე მედიასაშუალებაში გამეორებული განცხადება თითოეულში ცალ-ცალკე ითვლება. |
| `annex.pipeline` | The pipeline collects the channels' websites, keeps the articles with a body, cleans the text with rule a5-v3, embeds each publication, clusters the window with BERTopic and assigns each publication to a topic or to the outlier group. The topic names were proposed by a model and reviewed by a person. This report reads the stored run by id and makes no model call. | პაიპლაინი აგროვებს არხების ვებგვერდებს, ინახავს ტექსტიან სტატიებს, ასუფთავებს ტექსტს a5-v3 წესით, თითოეულ პუბლიკაციას ვექტორად აქცევს, ფანჯარას BERTopic-ით აჯგუფებს და თითოეულ პუბლიკაციას თემას ან გამოკვეთილთა ჯგუფს მიაკუთვნებს. თემების სახელები მოდელმა შესთავაზა და ადამიანმა გადაამოწმა. ეს ანგარიში ინახულ რბენს id-ით კითხულობს და მოდელს არ იძახებს. |
| `annex.run` | Run: {run_id} (read by id, never as the newest). | რბენი: {run_id} (წაკითხულია id-ით და არა როგორც უახლესი). |
| `annex.method` | Method version: {method_version}. | მეთოდის ვერსია: {method_version}. |
| `annex.cleaning` | Text cleaning rule {rule}; frozen boilerplate list {path} (sha256 {sha}). | ტექსტის გაწმენდის წესი {rule}; გაყინული სია {path} (sha256 {sha}). |
| `annex.decisions` | Decisions cited: D-048, D-053, D-055, D-057, D-059, D-062, D-064. | დასახელებული გადაწყვეტილებები: D-048, D-053, D-055, D-057, D-059, D-062, D-064. |
| `annex.reproduce` | Reproduce: {command} | გამეორება: {command} |
| `footer.template` | Run {run8} · window {start} to {end} · generated {date} · commit {sha7} · Atlas project — Ilia Chavchavadze Center | რბენი {run8} · ფანჯარა {start} — {end} · შედგა {date} · commit {sha7} · Atlas project — Ilia Chavchavadze Center |
| `draft.banner` | DRAFT — not for circulation | DRAFT — not for circulation |
| `ka_banner.not_reviewed` | Georgian text not yet reviewed | Georgian text not yet reviewed |
| `ka_banner.changed` | Georgian text changed since review | Georgian text changed since review |
| `csv.rank` | rank | rank |
| `csv.topic_id` | topic_id | topic_id |
| `csv.label_en` | label_en | label_en |
| `csv.label_ka` | label_ka | label_ka |
| `csv.n` | n | n |
| `csv.pooled_share` | pooled_share | pooled_share |
| `csv.share_imedi` | share_imedi | share_imedi |
| `csv.share_rustavi2` | share_rustavi2 | share_rustavi2 |
| `csv.share_postv` | share_postv | share_postv |
| `csv.share_gpb` | share_gpb | share_gpb |
| `csv.share_tvpirveli` | share_tvpirveli | share_tvpirveli |
| `csv.share_formula` | share_formula | share_formula |
| `csv.s_pro` | s_pro | s_pro |
| `csv.s_opp` | s_opp | s_opp |
| `csv.gap_pp` | gap_pp | gap_pp |
| `csv.ratio` | ratio | ratio |
| `csv.only` | only | only |
| `csv.split` | split | split |
| `csv.date` | date | date |
| `csv.pro` | pro_count | pro_count |
| `csv.opp` | opp_count | opp_count |
| `csv.source_id` | source_id | source_id |
| `csv.name_en` | name_en | name_en |
| `csv.leaning` | leaning | leaning |
| `csv.in_figures` | in_figures | in_figures |
| `csv.n_stored` | n_stored | n_stored |
| `csv.n_with_body` | n_with_body | n_with_body |
| `csv.n_modelled` | n_modelled | n_modelled |
| `csv.n_outliers` | n_outliers | n_outliers |
| `csv.body_coverage` | body_coverage | body_coverage |
| `csv.exclusion` | exclusion | exclusion |
| `csv.yes` | yes | yes |
| `csv.no` | no | no |
| `csv.other_topics` | other topics | other topics |
| `csv.not_assigned` | not assigned to any topic | not assigned to any topic |

## Topic labels (20 named topics, newest review row per topic)

| Topic ID | label_en | label_ka |
|---|---|---|
| 0 | Constitutional Court case against opposition parties | საკონსტიტუციო სარჩელი ოპოზიციური პარტიების წინააღმდეგ |
| 2 | Georgia-EU relations | საქართველო-ევროკავშირის ურთიერთობები |
| 5 | China-Georgia relations | ჩინეთ-საქართველოს ურთიერთობები |
| 1 | Explosion in Ponichala | აფეთქება ფონიჭალაში |
| 3 | Russia–Georgia relations and the Minsk dialogue | რუსეთ-საქართველოს ურთიერთობები და დიალოგი მინსკში |
| 9 | Culture and theater | კულტურა და თეატრი |
| 4 | Condolences after the Ponichala explosion | სამძიმარი ფონიჭალის ტრაგედიის გამო |
| 15 | Sport and national teams | სპორტი და ეროვნული ნაკრებები |
| 10 | Illegal drug trafficking | ნარკოტიკული საშუალების უკანონო ბრუნვა |
| 6 | Georgia–Azerbaijan relations | საქართველო-აზერბაიჯანის ურთიერთობები |
| 8 | Beşiktaş fans incident in Batumi | ბეშიქთაშის გულშემატკივრების ინციდენტი ბათუმში |
| 7 | Surrogacy ban in Georgia | სუროგაციის აკრძალვა საქართველოში |
| 17 | Arrests for fraud and theft | დაკავებები თაღლითობისა და ქურდობის ბრალდებით |
| 12 | Metropolitan Iob and the government | მიტროპოლიტი იობი და ხელისუფლება |
| 25 | Protests and strikes in Europe | საპროტესტო აქციები და გაფიცვები ევროპაში |
| 20 | Iran-US tensions | ირან-აშშ დაძაბულობა |
| 11 | "USAID files" and colour-revolution allegations | „USAID-ის ფაილები“ და ფერადი რევოლუციების ბრალდებები |
| 16 | Tsotne Ivanishvili and Hong Kong University | ცოტნე ივანიშვილი და ჰონგ-კონგის უნივერსიტეტი |
| 14 | Ukraine peace negotiations | უკრაინის სამშვიდობო მოლაპარაკებები |
| 35 | Donald Trump and US Politics | დონალდ ტრამპი და აშშ-ის პოლიტიკა |
