# WEB-TOPIC-LABELS-REVIEW — the pilot run's twenty G3 topics, for George's hand review

Generated 2026-12-13 05:14 UTC from run `8585f1fb18ae44a5b64c442bdea3a0e7`
(window 2026-11-01 … 2026-11-30, method `webtopic-bertopic-paraphrase-multilingual-mpnet-base-v2-1+chunk_mean-chunk_mean-1`).

Labels proposed by **DeepSeek** (`deepseek-chat`, prompt `webtopic-label-v1`) for all 122 topics of
the run: `label_ka` filled for 122, `label_en` for 122. The twenty topics below are the G3 sample,
largest first.

Cross-vendor check (FR-17): **not measured.** `gemini-3-flash-preview` answered 6 of these twenty
prompts in this pass and then ran out of free-tier quota, which is not retried (SPEC-005 FR-5); the fit
compared those few and stopped below FR-17's ten, so no agreement figure was recorded.
The answers appear below as **anecdotes**: they are *not* a measurement, no gate reads them, and
nothing here is published as a name without a verdict.

One finding belongs to the method, not to this run: every reply Gemini sent was a JSON blob
(`{"label_ka": …}`) rather than the two `KA:`/`EN:` lines the prompt asks for, so `parse_topic_label`
reads it as no label at all. A future cross-vendor pass must either accept JSON in the validator's
parser or pin a stricter prompt — as it stands, ten JSON answers would have scored 0 % agreement
and looked like two vendors naming the same cluster differently.

How to review: read the two representative headlines against the proposed label. Put `ok` or
`rename to: <the name you want>` on each `verdict:` line — an empty verdict is *not read* and the topic
will not be published under this name. A renamed topic keeps its keywords as the audit trail.

## topic 0 — 517 publication(s)

- label_ka: საკონსტიტუციო სასამართლო და პარტიები
- label_en: Constitutional Court and political parties
- top terms: საკონსტიტუციო, სასამართლოს, საკონსტიტუციო სასამართლოს, სასამართლო, საკონსტიტუციო სასამართლოში, პარტიების, სასამართლოში, კონსტიტუციური, ნაციონალური, სარჩელის
- representative headlines:
  - 2026-11-16 · gpb — ლევან მახაშვილი - ოპოზიციონერები პირდაპირ ეთერში საზოგადოებას თვალებში ნაცარს აყრიან, პოლიტიკური ჟონგლიორობაა, რასაც საკონსტიტუციო სასამართლოში მათგან ვისმენთ _(representative)_
  - 2026-11-06 · imedi — კახა კალაძე: საკონსტიტუციო სასამართლოს წარვუდგინეთ არგუმენტები, რომ კონკრეტული პარტიები ქვეყნის წინააღმდეგ მოქმედებენ _(representative)_
- second vendor (`gemini-3-flash-preview`, anecdote — not a figure): საკონსტიტუციო სასამართლოში სარჩელების განხილვა და პოლიტიკური პროცესები
- verdict:

## topic 2 — 437 publication(s)

- label_ka: საქართველო-ევროკავშირის ურთიერთობები
- label_en: Georgia-EU relations
- top terms: საქართველოსთან, ბრიუსელის, დაკავშირებადობის, ევროკავშირთან, მაკა, ევროკავშირი, გაფართოების, ბოჭორიშვილმა, ევროკავშირში, ევროპულ
- representative headlines:
  - 2026-11-26 · postv — ეკა სეფაშვილი ნიდერლანდურ გამოცემა NieuwRechts-თან ინტერვიუში: ევროკავშირში გაწევრიანებას იარაღად იყენებენ – საქართველოს სურს ევროკავშირის წევრობა, თუმცა უარს ამბობს ბრიუსელის პოლიტიკურ ზეწოლას დაემორჩილოს _(representative)_
  - 2026-11-10 · gpb — ეკა სეფაშვილი - საქართველოში არ და ვერ მოხერხდება ევროინტეგრაციის პროცესის პოლიტიზირება, ამას უზრუნველყოფს ხალხი და ხელისუფლება, რომელიც ქვეყნის ინტერესებს წარმატებით იცავს _(representative)_
- second vendor (`gemini-3-flash-preview`, anecdote — not a figure): საქართველოს ევროინტეგრაცია და ევროკავშირის გაფართოება
- verdict:

## topic 5 — 350 publication(s)

- label_ka: ჩინეთ-საქართველოს ურთიერთობები
- label_en: China-Georgia relations
- top terms: ჩინეთის, ჩინეთი, ვიცე, ჩინეთში, ჩინეთთან, სავაჭრო, ვიზიტი, ჩინეთს, ურთიერთობების, სტრატეგიული
- representative headlines:
  - 2026-11-05 · rustavi2 — დავით ჩიხელიძე მარიამ ქვრივიშვილის ჩინეთში ვიზიტზე: ჩინეთთან ურთიერთობა გვაჩვენებს, რას ნიშნავს რეალური სტრატეგიული პარტნიორობა _(representative)_
  - 2026-11-08 · gpb — ირაკლი კობახიძე და ჩინეთის ვიცე-პრეზიდენტი ორი ქვეყნის ბიზნესსაზოგადოების წარმომადგენლებს შეხვდნენ _(representative)_
- second vendor (`gemini-3-flash-preview`, anecdote — not a figure): საქართველოსა და ჩინეთის ეკონომიკური და დიპლომატიური ურთიერთობები
- verdict:

## topic 1 — 315 publication(s)

- label_ka: აფეთქება ფონიჭალაში
- label_en: Explosion in Ponichala
- top terms: ფონიჭალაში, აფეთქება, აფეთქების, ნანგრევებიდან, მდგომარეობა, სამაშველო, კლინიკაში, აფეთქების შედეგად, კორპუსში, გაზის
- representative headlines:
  - 2026-11-19 · rustavi2 — ნანგრევებიდან მეექვსე ადამიანის ცხედარი ამოასვენეს - ფონიჭალაში სამძებრო-სამაშველო ოპერაცია დასრულდა _(representative)_
  - 2026-11-19 · rustavi2 — აფეთქება ფონიჭალაში - 8 საათიანი სამაშველო ოპერაციის შემდეგ ნანგრევებიდან 3 წლის ბავშვი უვნებლად ამოიყვანეს _(representative)_
- second vendor (`gemini-3-flash-preview`, anecdote — not a figure): აფეთქება ფონიჭალაში და დაშავებულთა მდგომარეობა
- verdict:

## topic 3 — 268 publication(s)

- label_ka: რუსეთთან ურთიერთობა და დიპლომატია
- label_en: Relations with Russia and diplomacy
- top terms: რუსეთთან, მინსკში, ღვინის, მიხაილ, ქართული ღვინის, საქმეთა მინისტრის, საგარეო საქმეთა, ურთიერთობის, დიპლომატიური, ზურაბაშვილი
- representative headlines:
  - 2026-11-26 · rustavi2 — ნიკოლოზ მეტრეველი: "ნაციონალური მოძრაობა" ორმაგი სტანდარტით მოქმედებს - ქვეყნის შიგნით ხელისუფლებას პრორუსულობაში ადანაშაულებს, მაშინ, როდესაც თავად რუსეთის მიმართ პოლიტიკური გზავნილებით ხელისუფლებაში დაბრუნებას ცდილობს _(representative)_
  - 2026-11-26 · netgazeti — “რა შეუკვეთეს და რა ჩამოვიდა” რუსეთთან პირდაპირი მოლაპარაკებებიდან – ინტერვიუ _(representative)_
- second vendor (`gemini-3-flash-preview`, anecdote — not a figure): ურთიერთობები რუსეთთან და დიპლომატიური შეხვედრები
- verdict:

## topic 9 — 204 publication(s)

- label_ka: კულტურა და თეატრი
- label_en: Culture and theater
- top terms: კულტურის, თეატრის, კულტურული, შემოქმედებითი, მაია, მაია ბითაძე, ბითაძე, მემკვიდრეობის, ფილმის, თეატრი
- representative headlines:
  - 2026-11-06 · imedi — კულტურის მინისტრმა მაია ბითაძემ ქუთაისის ლადო მესხიშვილის სახელობის პროფესიული სახელმწიფო დრამატული თეატრის ინფრასტრუქტურის მდგომარეობის შესახებ დეტალური ინფორმაცია მოისმინა _(representative)_
  - 2026-11-06 · rustavi2 — კულტურის მინისტრი ქუთაისის ლადო მესხიშვილის სახელობის სახელმწიფო დრამატული თეატრის ინფრასტრუქტურული მიმართულებით არსებულ მდგომარეობას გაეცნო _(representative)_
- second vendor (`gemini-3-flash-preview`, anecdote — not a figure): კულტურა, ხელოვნება და საზოგადოებრივი ღონისძიებები
- verdict:

## topic 4 — 187 publication(s)

- label_ka: სამძიმარი გარდაცვალების გამო
- label_en: Condolences on death
- top terms: ფონიჭალაში, დაღუპულთა, მწუხარებას, მომხდარი, ახლობლებს, სამძიმარს, ღრმა, ტრაგედიის, გამოჯანმრთელებას, ღრმა მწუხარებას
- representative headlines:
  - 2026-11-20 · gpb — მიხეილ ყაველაშვილი - ფონიჭალაში მომხდარმა თითოეული ჩვენგანი შეძრა, თანაგრძნობას ვუცხადებ დაღუპულთა ოჯახებს, დაშავებულებს გამოჯანმრთელებას ვუსურვებ, მთელი საქართველო გლოვობს დიდ დანაკარგს _(representative)_
  - 2026-11-20 · gpb — გივი მიქანაძე ფონიჭალაში ტრაგედიის დროს დაღუპულთა ოჯახებს სამძიმარს უცხადებს _(representative)_
- verdict:

## topic 15 — 174 publication(s)

- label_ka: კალათბურთის ეროვნული ნაკრები
- label_en: National Basketball Team
- top terms: ნაკრები, ჩემპიონატის, ნაკრების, ერთა, ქულა, დაამარცხა, ლიგის, სპორტი, ნაკრებს, მატჩი
- representative headlines:
  - 2026-11-30 · rustavi2 — ერთი ნაბიჯი მსოფლიო ჩემპიონატამდე. როცა მიზანი ასე ახლოა - საქართველოს ბანკი, საკალათბურთო ნაკრების მთავარი სპონსორი _(representative)_
  - 2026-11-26 · gpb — საქართველოს ნაკრებმა მსოფლიო ჩემპიონატის საკვალიფიკაციო ეტაპზე საბერძნეთი დაამარცხა _(representative)_
- verdict:

## topic 10 — 168 publication(s)

- label_ka: ნარკოტიკული საშუალების უკანონო ბრუნვა
- label_en: Illegal drug trafficking
- top terms: ნარკოტიკული, განსაკუთრებით დიდი, დიდი ოდენობით, ოდენობით, ოდენობით ნარკოტიკული, ნარკოტიკული საშუალების, 260, საშუალების, უკანონო, საშუალების უკანონო
- representative headlines:
  - 2026-11-25 · gpb — პოლიციამ თბილისში სარეალიზაციოდ გამზადებული განსაკუთრებით დიდი ოდენობით სხვადასხვა სახის ნარკოტიკი ამოიღო, დაკავებულია ექვსი პირი _(representative)_
  - 2026-11-02 · gpb — სამართალდამცველებმა ნარკოდანაშაულის ბრალდებით შვიდი პირი დააკავეს _(representative)_
- verdict:

## topic 6 — 165 publication(s)

- label_ka: აზერბაიჯან-საქართველოს სტრატეგიული თანამშრომლობა
- label_en: Azerbaijan-Georgia strategic cooperation
- top terms: აზერბაიჯანის, მაკა, ილჰამ, აზერბაიჯანს, აზერბაიჯანში, სტრატეგიული, თანამშრომლობის, აზერბაიჯანის რესპუბლიკის, ბოჭორიშვილი, მაკა ბოჭორიშვილი
- representative headlines:
  - 2026-11-24 · gpb — ჯეიჰუნ ბაირამოვი - საქართველოს პრემიერის ვიზიტის დროს მიღწეულია შეთანხმება აზერბაიჯანიდან ბუნებრივი აირის მიწოდებაზე, ხელი მოეწერა ელექტროენერგიის მიწოდებაზე შეთანხმებასაც, მნიშვნელოვანია ტრანზიტთან დაკავშირებული პროექტებიც _(representative)_
  - 2026-11-25 · rustavi2 — მაკა ბოჭორიშვილი აზერბაიჯანის რესპუბლიკის პრემიერ-მინისტრს, ალი ასადოვს შეხვდა _(representative)_
- verdict:

## topic 8 — 145 publication(s)

- label_ka: თურქეთ-საქართველოს ფეხბურთის მატჩი ბათუმში
- label_en: Turkey-Georgia football match in Batumi
- top terms: მატჩის, ბათუმში, თურქეთის, ბეშიქთაშის, საფეხბურთო, გულშემატკივრების, სტადიონზე, თურქი, გულშემატკივართა, თურქული
- representative headlines:
  - 2026-11-27 · rustavi2 — შეურაცხმყოფელი შეძახილები, საზოგადოებრივი წესრიგის დარღვევა, მუნიციპალური ინვენტარის განადგურება და დაპირისპირება - საქართველოს შს მინისტრმა ბათუმის სტადიონზე მომხდარი ინციდენტის დეტალები განმარტა _(representative)_
  - 2026-11-27 · tvpirveli — „ბეშიქთაშისა“ და „ჰაპოელის“ მატჩის დროს ბათუმში დაკავებული თურქეთის ყველა მოქალაქე თავისუფალია - ზურაბ პატარაძე _(representative)_
- verdict:

## topic 7 — 142 publication(s)

- label_ka: სუროგაციის აკრძალვა საქართველოში
- label_en: Surrogacy ban in Georgia
- top terms: სუროგაციის, სუროგაცია, სუროგაციის აკრძალვის, აკრძალვის, ქალის, საქართველოში სუროგაციის, ექსპლუატაცია, ქალების, რისკები, კომერციული
- representative headlines:
  - 2026-11-23 · rustavi2 — საქართველოში სუროგაცია იკრძალება - საპარლამენტო უმრავლესობის წევრების შეფასებით, სუროგაცია, რომელიც ხშირად ბიზნესად იქცევა, ქალთა და ბავშვთა უფლებების უხეში დარღვევაა _(representative)_
  - 2026-11-23 · rustavi2 — სამართლებრივი კუთხით, მნიშვნელოვანი საფრთხის შემცველია სუროგაცია, სწორედ ამიტომ არის მსოფლიოს უდიდეს ნაწილში აკრძალული - დავით მათიკაშვილი _(representative)_
- verdict:

## topic 17 — 142 publication(s)

- label_ka: ორგანიზებული დანაშაული და დაკავებები
- label_en: Organized crime and arrests
- top terms: დააკავეს, ოდენობით თანხის, ბრალდებით, თანხის, დიდი ოდენობით, ოდენობით, ბრალდებულმა, დაუფლების, სამართალდამცველებმა, დადგინდა
- representative headlines:
  - 2026-11-21 · rustavi2 — თაღლითობის ბრალდებით თბილისში ერთი პირი დააკავეს - ბრალდებულმა ორ მოქალაქეს სავალუტო ბიზნესში ჩართვა და ყოველთვიური მოგების მიღება შესთავაზა _(representative)_
  - 2026-11-21 · tvpirveli — სავალუტო ბიზნესში ჩართვის დაპირებით მოქალაქეებს 187 956 ლარი გაოსძალა - დაკავებულია 1 პირი _(representative)_
- verdict:

## topic 12 — 138 publication(s)

- label_ka: მეუფე იობის სასულიერო საქმიანობა
- label_en: Metropolitan Job's ecclesiastical activity
- top terms: მეუფე, სასულიერო, იობის, იობი, ეკლესიის, მეუფე იობის, საპატრიარქოს, მეუფე იობი, ქადაგებისას, იობმა
- representative headlines:
  - 2026-11-11 · formula — გიორგი თარგამაძის ედიტორიალი: "არა - საოცნებო" ამბიონი _(representative)_
  - 2026-11-15 · rustavi2 — ნიკოლოზ მეტრეველი მეუფე გიორგი ჯამდელიანს: მეუფე იობს სრული უფლება აქვს, ხელისუფლება გააკრიტიკოს, საქართველოს მოქალაქეებს კი აქვთ სრული უფლება, თქვენსა და მეუფე იობის საჯარო განცხადებებს უპასუხონ _(representative)_
- verdict:

## topic 25 — 138 publication(s)

- label_ka: საპროტესტო აქციები საფრანგეთში
- label_en: Protests in France
- top terms: საპროტესტო, გაფიცვა, აქციები, საყოველთაო, გაფიცვის, საფრანგეთში, საპროტესტო აქციები, აქცია, აქციის, ცხოვრების
- representative headlines:
  - 2026-11-05 · rustavi2 — საფრანგეთში მასშტაბური საპროტესტო დემონსტრაციები მიმდინარეობს, რომელშიც ასი ათასობით ადამიანი მონაწილეობს - ქვეყანაში საყოველთაო გაფიცვის დღე დაიწყო _(representative)_
  - 2026-11-06 · rustavi2 — საფრანგეთის ქუჩებში 1 600 000 ადამიანი გამოვიდა, რაც ბოლო წლების უპრეცედენტო რაოდენობაა - საფრანგეთის მსგავსად, საპროტესტო აქციები ევროპის არაერთ ქვეყანაში მიმდინარეობს _(representative)_
- verdict:

## topic 20 — 137 publication(s)

- label_ka: ირან-აშშ დაძაბულობა
- label_en: Iran-US tensions
- top terms: ირანის, ირანი, ირანს, ირანმა, აშშ სამხედრო, ისლამური, დონალდ, ჰორმუზის, საზღვაო, საუდის
- representative headlines:
  - 2026-11-17 · imedi — CNN: აშშ-ის დაზვერვას აქვს ინფორმაცია, რომ ირანი ვაშინგტონში „ბინძური ბომბის“ აფეთქების გეგმებს ამუშავებს _(representative)_
  - 2026-11-10 · imedi — დონალდ ტრამპი ირანზე: ამ ეტაპზე სამხედრო ოპერაცია არცთუ ისე საჭიროა, მაგრამ ჩვენ, მიუხედავად ამისა, იერიშისთვის მზადყოფნას ვინარჩუნებთ _(representative)_
- verdict:

## topic 11 — 120 publication(s)

- label_ka: USAID-ის და ფერადი რევოლუციების კრიტიკა
- label_en: Criticism of USAID and color revolutions
- top terms: usaid, უცხოური, საერთაშორისო განვითარების, რევოლუციების, ფერადი, საინფორმაციო, ილონ, ქსელის, არასამთავრობო, გამჭვირვალობის
- representative headlines:
  - 2026-11-26 · rustavi2 — USAID-ის ფაილები USAID-ის წინააღმდეგ - დოკუმენტები დეტალურად აღწერს, როგორ ქმნიდა ამერიკის საერთაშორისო განვითარების სააგენტო წლების განმავლობაში ფერადი რევოლუციების გლობალურ მანქანას, მათ შორის საქართველოში _(representative)_
  - 2026-11-29 · rustavi2 — USAID-ის სკანდალური არქივი, რომელიც პროპაგანდისტული ქსელის საქმიანობას ააშკარავებს - სად გადის ზღვარი დემოკრატიის მხარდაჭერასა და სხვა ქვეყნის საზოგადოებრივ აზრზე გავლენას შორის _(representative)_
- verdict:

## topic 16 — 120 publication(s)

- label_ka: ცოტნე ივანიშვილი ჰონგ-კონგის უნივერსიტეტში
- label_en: Cotne Ivanishvili at Hong Kong University
- top terms: კონგის, ჰონგ კონგის, ჰონგ, ცოტნე, უნივერსიტეტში, ივანიშვილის, უნივერსიტეტთან, სწავლის, ქართველ, უნივერსიტეტი
- representative headlines:
  - 2026-11-30 · gpb — გივი მიქანაძე - ცოტნე ივანიშვილის აქტიური ჩართულობითა და პირადი კონტაქტების დახმარებით შესაძლებელი გახდა ჰონგ კონგის უნივერსიტეტის ხელმძღვანელობასთან პირდაპირი კომუნიკაციის დამყარება _(representative)_
  - 2026-11-28 · gpb — გივი მიქანაძე - ჰონგ კონგის უნივერსიტეტთან თანამშროლობის დაწყება ცოტნე ივანიშვილის ძალისხმევის დამსახურებაა, მისი შუამდგომლობა გახდა საფუძველი, რომ ქართველ ახალგაზრდებს უნიკალური შესაძლებლობა ეძლევათ _(representative)_
- verdict:

## topic 14 — 119 publication(s)

- label_ka: უკრაინის სამშვიდობო მოლაპარაკებები
- label_en: Ukraine peace negotiations
- top terms: მოლაპარაკებების, უკრაინის, აბუ, მოლაპარაკებებში, ჯარედ, კუშნერი, აბუ დაბიში, დაბიში, მოლაპარაკებები, სამშვიდობო
- representative headlines:
  - 2026-11-12 · gpb — ჯარედ კუშნერი - ევროპის მხრიდან გარკვეულ ძვრებს ვხედავთ, ისინი გამოხატავენ მოლაპარაკებებში მონაწილეობის სურვილს, ასევე სურვილს, დაასრულონ ეს კონფლიქტი _(representative)_
  - 2026-11-17 · gpb — ალექსანდერ სტუბი - დიდი ხნის განმავლობაში რუსეთთან ურთიერთობის წარმართვას აშშ-ს ვანდობდით, რაც, ჩემი აზრით, უპასუხისმგებლობაა, ევროპელმა ლიდერებმა პუტინთან პირდაპირი კომუნიკაცია უნდა დაამყარონ _(representative)_
- verdict:

## topic 35 — 116 publication(s)

- label_ka: დონალდ ტრამპი და აშშ-ის პოლიტიკა
- label_en: Donald Trump and US Politics
- top terms: ტრამპი, დონალდ, იმპიჩმენტის, დონალდ ტრამპი, პიტ, წარმომადგენელთა, კონგრესის, შუალედურ, ტრამპმა, დემოკრატებმა
- representative headlines:
  - 2026-11-04 · gpb — დონალდ ტრამპი - ირანთან ომმა რესპუბლიკელების მარცხზე, დიდი ალბათობით, გავლენა მოახდინა, თუმცა სამხედრო ოპერაციის დაწყების გადაწყვეტილებას კვლავ მივიღებდი _(representative)_
  - 2026-11-05 · gpb — „სიენენი“ - აშშ-ის წარმომადგენელთა პალატამ ირანთან ომის გამო, შესაძლოა, პიტ ჰეგსეტის იმპიჩმენტის საკითხს კენჭი უყაროს _(representative)_
- verdict:

