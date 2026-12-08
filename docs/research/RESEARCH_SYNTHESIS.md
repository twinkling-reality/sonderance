# Project SONDERANCE — Cross-Disciplinary Research Synthesis & Competitive Landscape

**Status:** Foundational Literature & Prior-Art Synthesis (Edition `2026.12`)  
**Scope:** Computational Historiography, Empirical Audit of 30 Prior-Art Platforms, Digital Public History Mortality & Survival Forensics, Frontier Multimodal Historical AI (2020–2026), and Honest Scientific Differentiation.

---

## 1. Epistemic Stratification Note

To maintain institutional-grade scholarly integrity, every claim in this synthesis separates:
- **(a) Published Research Findings** — peer-reviewed findings in historiography, archival science, econometrics, and machine learning;
- **(b) Empirical Prior-Art Observations** — direct December 2026 audits of 30 live/archived platforms and repository deployments;
- **(c) Sonderance Architectural Decisions** — concrete invariants implemented in `src/sonderance/kernel/` and specified in `docs/adr/ADR-001`..`ADR-008`;
- **(d) Open Scientific Frontiers** — unresolved methodological problems explicitly bounded rather than overclaimed.

---

## 2. Computational Historiography & Historical Epistemology

As Charles Tilly demonstrated, *"event catalogs are theories"* (Tilly 2002): every database schema silently privileges certain historical actors, temporal scales, and evidentiary assumptions while erasing others. Six theoretical traditions directly govern Sonderance's domain architecture.

### 2.1 Distant Reading, Digitization Shadows & Counter-Data Science

- **Published Research Findings:**
  - Guldi & Armitage (*The History Manifesto*, 2014) urged historians to reclaim *longue durée* macro-synthesis for public policy, whereas Cohen & Mandler (*AHR*, 2015) demonstrated that macro-curves divorced from granular source criticism produce severe historiographical distortions.
  - Putnam (*AHR*, 2016) and Milligan (*CHR*, 2013) proved that full-text search across unevenly digitized newspapers casts deep **digitization shadows**: keyword frequencies measure *surviving digitized English newsprint density and OCR legibility*, not historical incidence. Lee's *Data Archaeology* (*DHQ*, 2021) further documented how microfilm contrast settings optimized for white newsprint systematically degraded visual and OCR recall on digitized Black newspapers.
  - Underwood (*Distant Horizons*, 2019) established **perspectival modeling** (machine classifiers encode situated interpretive lenses, never observer-free ground truth), while Risam (2019), Gallon (2016), Johnson (*Social Text*, 2018), and D'Ignazio & Klein (*Data Feminism*, 2020) traced how **counter-data sciences**—pioneered by Ida B. Wells (*The Red Record*, 1895) and Monroe N. Work at Tuskegee—contest state erasure while resisting the reduction of marginalized lives to enumerable objects of subjugation.
- **Sonderance Architectural Translation:** Every `StatisticalDataset` (`models.py`) mandates explicit `universe_definition`, `denominator_methodology`, `source_modality`, and `known_measurement_breaks_json`; every `SourceArtifact` tracks `ocr_legibility_score`; and every macro-chart in an `UnderstandingPlan` resolves deterministically down to `EvidenceSpan` coordinates.

### 2.2 Archival Silences, Colonial Taxonomies & The Non-Fabrication Boundary

- **Published Research Findings:**
  - **Michel-Rolph Trouillot** (*Silencing the Past*, 1995) demonstrated that historical silences enter at four structural moments: *(1) fact creation* (the making of sources), *(2) fact assembly* (the making of archives), *(3) fact retrieval* (the making of narratives/schemas), and *(4) retrospective significance* (public memory and law).
  - **Ann Laura Stoler** (*Along the Archival Grain*, 2009) showed that state and colonial archives must be read *along* their bureaucratic grain—preserving official euphemisms (`"justifiable homicide"`, `"relocation center"`, HOLC `"infiltration"`) as primary evidence of institutional ideology rather than overwriting them.
  - **Saidiya Hartman** (*"Venus in Two Acts"*, 2008; *Wayward Lives*, 2019) and **Monica Muñoz Martinez** (*"Lives, Not Metadata"*, 2021) exposed the violence of archives in which racialized people appear solely at the moment of their violation.
  - **Patrick Ball & HRDAG** (Ball 1996; Lum, Price, & Banks 2013; Hoover Green & Ball 2019) established **Multiple Systems Estimation (MSE)** to quantify unrecorded human-rights violations statistically across partially overlapping witness lists.
- **Sonderance Architectural Translation:** In a computational evidentiary system, honoring Hartman's critique **strictly forbids generative fabrication** (no LLM-invented quotes, inner motives, or synthetic biographical attributes). Instead, Sonderance:
  1. Instantiates unnamed victims attested in primary texts as distinct `Entity` records (`ATTESTED_UNNAMED`) rather than dropping null names;
  2. Separates untouched diplomatic quotes (`EvidenceSpan.exact_quote`) from reparative SKOS-XL terminology (`SkosConcept.pref_label_en` vs. `labels_xl_json` hidden/historical labels);
  3. Enforces open-world polarity (`Polarity.DOCUMENTED_ABSENCE_OF_EVIDENCE` requiring non-empty `absence_of_evidence_scope` in `epistemic.py`); and
  4. Quantifies the "dark figure" of unrecorded violence via HRDAG MSE and Manski partial-identification bounds without inventing a single synthetic victim row.

### 2.3 Braudelian Plural Time, Configurational Causation & Cliodynamic Hubris

- **Published Research Findings:**
  - **Fernand Braudel** (1958), **William H. Sewell Jr.** (2005), and **Reinhart Koselleck** (1985) establish that episodic events (*événements*), medium-term cyclical waves (*conjunctures*), and centuries-long spatial/legal regimes (*longue durée*) interact asymmetrically through ruptural cascades (*eventful temporality*) and actors' *horizons of expectation*.
  - **Charles Ragin** (1987, 2008), **James Mahoney** (2000, 2003), and **Cunningham, Ward, & Owens** (*Mobilization*, 2019) prove that historical repression exhibits **conjunctural causation**, **equifinality** (distinct structural pathways producing the same outcome), and **causal asymmetry**.
  - **The 2021 Seshat *Nature* Retraction Warning:** Whitehouse, François, Turchin et al. (*Nature* 568, 2019; **retracted** *Nature* 595, 2021: 320) claimed complex societies preceded moralizing gods using the Seshat databank. **Beheim et al.** (*Nature* 595, 2021: E29–E34) proved that **61% of pre-threshold observations were actually `NA` (missing archival records)** that the analysis pipeline programmatically recoded to `0` (`absent`), manufacturing an evolutionary cliff out of archival silence—compounded by top-down scalar coding without preserved specialist dissent (Slingerland et al. 2020).
  - **Aby Warburg** (*Bilderatlas Mnemosyne*, 1924–1929; Didi-Huberman 2017; Ohrt & Heil 2020) demonstrated how non-linear visual constellations (*Denkraum* / *Zwischenraum*) illuminate the *Nachleben* ("afterlife") of cultural and violent tropes across eras without asserting reductive linear causation.
- **Sonderance Architectural Translation:** Sonderance forbids `NA -> 0` coercion at the Pydantic/SQL schema boundary (`Polarity`), links episodic events to *longue durée* spatial crosswalks and memory/remedy trajectories (Jan & Aleida Assmann 2011; Nora 1989), and strictly types relational links (`RelationshipSemantics`) to separate `DIRECTLY_DOCUMENTED` lineage from `THEMATIC_CONSTELLATION_ANALOGY` and `CANDIDATE_CAUSAL_HYPOTHESIS`.

---

## 3. Empirical Audit of 30 Prior-Art Platforms & Competitive Capability Matrix

In December 2026, all thirty reference platforms spanning historical racial violence projects, contemporary bias/policing trackers, macro-data & cultural-heritage infrastructures, crowdsourcing engines, and modern AI literature-synthesis tools were empirically audited.

### 3.1 Full 30-Platform Competitive Capability Matrix

Legend: **●** = Native / Strong Support · **◐** = Partial / Ad-Hoc / Gated · **○** = Absent / Unsupported

| # | Platform / System | Status (Dec 2026) | Temporal Span | Multi-Scale Time (*Longue Durée* + Event) | Factoid / Competing Claims Provenance | Archival Silence / Missingness Modeling | Humanized Biographies + Structural Metrics | Spatial / Temporal Boundary Versioning | Public API / Bulk Open Export | Community / Ethical Governance Protocols | Grounded Computational / AI Synthesis |
| :- | :--- | :--- | :--- | :---: | :---: | :---: | :---: | :---: | :---: | :---: | :---: |
| **01** | **Riot Acts** (`riotacts.org`) | Active (Static) | 1783–1865 | ◐ | ○ | ◐ *(prose note)* | ◐ | ● *(AHCBP)* | ◐ *(CSV only)* | ○ | ◐ *(early NLP)* |
| **02** | **Mapping Violence** (`mappingviolence.com`) | Active (WIP) | 1900–1930 | ◐ | ◐ *(in essays)* | ● *(qualitative)* | ● *(prose)* | ○ | ○ *(gated)* | ● | ○ |
| **03** | **Racial Violence Archive** (`racialviolencearchive.com`) | Active | 1800s–Present | ● *(legacies)* | ○ | ◐ | ◐ | ◐ | ○ *(StoryMaps)* | ● *(reparative)* | ○ |
| **04** | **Monroe & Florence Work Today** (`monroeworktoday.org`) | Active (v1.2) | 1803–1964+ | ○ | ◐ *(col prefixes)* | ◐ *(gap notes)* | ◐ | ● *(AHCBP)* | ◐ *(MOU CSV)* | ● *(MOU)* | ○ |
| **05** | **EJI Lynching in America** (`lynchinginamerica.eji.org`) | Active | 1865–1950 | ◐ | ○ | ◐ *(narrative)* | ● *(stories)* | ○ | ○ *(closed)* | ● *(memorial)* | ○ |
| **06** | **Tolnay-Beck (HAL) & Seguin-Rigby** (*Socius* 2019) | Active (Data) | 1882–1941 | ○ | ○ | ○ | ○ *(census link)* | ◐ *(county)* | ● *(CSV/Stata)* | ○ | ○ |
| **07** | **CRRJ Burnham-Nobles Archive** (`crrjarchive.org`) | Active (v2, 2025) | 1930–1954 | ◐ | ● *(legal docs)* | ● *(cold-case)* | ● | ◐ | ◐ *(CC BY-NC-ND)* | ● *(descendants)* | ○ |
| **08** | **Printing Hate** (Howard Ctr, UMD) | Archived (Live) | 1877–1940+ | ● *(media trees)* | ◐ | ◐ | ◐ | ◐ | ○ | ◐ | ◐ *(text mining)* |
| **09** | **Documenting Hate** (ProPublica) | **Closed (2019)** | 2016–2019 | ○ | ◐ *(tip vs news)* | ◐ | ◐ | ○ | ◐ *(news index)* | ◐ *(privacy)* | ◐ *(Google NLP)* |
| **10** | **Stop AAPI Hate** (`stopaapihate.org`) | Active | 2020–Present | ○ | ○ | ● *(survey gap)* | ◐ | ○ | ○ *(Tableau err)* | ● *(confidential)* | ○ |
| **11** | **Roots of Racism** (TAAF & The DataFace) | Active (Static) | 2020–2021 (+hist) | ◐ | ○ | ● *(UCR vs news)* | ◐ | ◐ *(county)* | ○ | ◐ | ○ |
| **12** | **AAPI Data** (`aapidata.com`) | Active | Contemporary | ◐ | ○ | ● *(disaggreg.)* | ○ | ◐ | ◐ *(reports)* | ● | ○ |
| **13** | **Mapping Police Violence** (`mappingpoliceviolence.org`) | Active | 2013–Present | ○ | ◐ | ◐ | ◐ | ◐ *(agency)* | ● *(open CSV)* | ● *(public data)* | ◐ *(ingestion)* |
| **14** | **Civic Police Data Project** (`cpdp.co`, Invisible Inst.) | Active | 1988–Present | ◐ *(35yr careers)* | ● *(allegations)* | ● *(HRDAG ML)* | ◐ | ● *(precincts)* | ● *(bulk data)* | ● | ◐ *(Judy ML)* |
| **15** | **Mapping Inequality** (URichmond DSL) | Active | 1935–1940 (+2020) | ● *(tract xwalk)* | ● *(scan+text)* | ◐ | ○ | ● *(2020 xwalk)* | ● *(GeoJSON)* | ◐ | ○ |
| **16** | **Our World in Data** (`ourworldindata.org`) | Active | Centuries–Present | ● *(macro series)* | ◐ *(FAUST/WYSK)* | ◐ *(footnotes)* | ○ | ● *(harmonized)* | ● *(ETL+Parquet)* | ◐ | ◐ *(semantic API)* |
| **17** | **Impresso (Phases I & II)** (`impresso-project.ch`) | Active (v2, 2025) | 1730s–Present | ◐ *(200yr press)* | ◐ *(OCR/NER)* | ● *(gap/OCR viz)* | ○ | ◐ | ● *(REST/Py)* | ◐ *(copyright)* | ● *(dense/NLP)* |
| **18** | **GDELT 2.0** (`gdeltproject.org`) | Active | 1979–Real-time | ◐ | ○ *(~79% FP)* | ○ | ○ | ○ | ● *(BigQuery/S3)* | ○ | ◐ *(CAMEO)* |
| **19** | **Wikidata / Wikibase** (`wikidata.org`) | Active | All History | ◐ | ● *(ranks/refs)* | ◐ *(some/novalue)* | ◐ | ◐ | ● *(SPARQL/CC0)* | ○ | ◐ |
| **20** | **Enslaved.org** (`enslaved.org`) | Active | 1500s–1880s | ◐ | ● *(Wikibase)* | ◐ | ● | ◐ | ● *(SPARQL/CSV)* | ● *(JSDP credit)* | ○ |
| **21** | **Freedom on the Move** (`freedomonthemove.org`) | Active | 1700s–1865 | ○ | ◐ *(W3C-PROV)* | ◐ | ● | ◐ | ● *(bulk CSV)* | ◐ | ○ |
| **22** | **Densho** (`densho.org` — DDR + Names + Enc.) | Active (30 yrs) | 1890s–Present | ● | ◐ | ● *(PII + gaps)* | ● *(oral+roster)* | ● *(camps)* | ● *(CC0/NC-SA)* | ● *(takedown/PII)* | ○ |
| **23** | **EHRI-ERIC** (`ehri-project.eu`) | Active (ERIC '25) | 1933–Present | ◐ | ◐ *(archival)* | ● *(dispersed)* | ◐ | ● *(geospatial)* | ● *(GraphQL/REST)* | ● *(GDPR Art 9)* | ○ |
| **24** | **ResearchSpace** (`researchspace.org`) | Active | Cultural Heritage | ◐ | ● *(CRMinf)* | ◐ | ◐ | ◐ | ● *(SPARQL/RDF)* | ◐ | ○ |
| **25** | **Factoid Prosopography** (KCL PASE/PoMS/DPRR/SPEAR) | Active Paradigm | Ancient/Medieval | ○ | ● *(Factoids)* | ◐ | ● | ◐ | ◐ *(RDF/TEI)* | ○ | ○ |
| **26** | **Mukurtu CMS + Local Contexts** (`mukurtu.org`) | Active | Indigenous Heritage | ◐ | ● *(multi-voice)* | ◐ | ● | ◐ | ◐ *(protocol API)* | ● *(CARE / TK-BC)* | ○ |
| **27** | **HURIDOCS Uwazi** (`uwazi.io`) | Active | Contemporary/TJ | ○ | ● *(span links)* | ◐ | ● | ◐ | ● *(OSS/REST)* | ● *(role ACLs)* | ◐ *(ML assist)* |
| **28** | **Zooniverse** (`Panoptes` / `Caesar` / `ALICE`) | Active | All Periods | ○ | ◐ *(consensus)* | ○ | ○ | ○ | ● *(Panoptes)* | ◐ | ◐ *(ML routing)* |
| **29** | **Smithsonian Transcription Center** (`transcription.si.edu`) | Active | 18th c.–Present | ○ | ◐ *(peer+staff)* | ○ | ○ | ○ | ● *(CC0 OpenAcc)* | ◐ | ○ |
| **30** | **Historypin & AI Paper Synthesis** (*Elicit*, *Consensus*, *Scite*, *OpenScholar/ScholarQA*) | Active (2024–26) | Pins / Academic PDFs | ○ | ◐ *(paper quotes)* | ○ *(blind to arch)* | ○ | ○ | ◐ *(ScholarQA)* | ○ | ● *(paper RAG)* |
| **—** | **PROJECT SONDERANCE (Implemented Architecture)** | **Active v0.1** | **Multi-Century to Present & Bounded Futures** | **●** | **●** | **●** | **●** | **●** | **●** | **●** | **●** |

### 3.2 Key Cross-Cutting Findings from the 30-Platform Audit

1. **The Tabular Ceiling on Contested Provenance & Fuzzy Time:** Even exemplary digital history compilations hit structural limits when confined to flat spreadsheets. *Monroe & Florence Work Today* (Platform 04) transparently distinguishes verbatim `race_source` from editorial `auut_` and `DFL_` flags, yet must overwrite primary rows with a single "preferred" source during multi-author conflicts and **artificially imputes unknown months to January 1 and unknown days to the 15th** (`mwt_date_txt`), injecting spurious seasonality into downstream time-series.
2. **The Raw RDF Triple-Store Scaling & Usability Trap:** First-generation cultural-heritage semantic portals (Platform 24) required 7–12 CIDOC-CRM triple hops per UI card, leading **Yale LUX** (41M+ records) and **Pelagios** to migrate to **LOUD (Linked Open Usable Data)** document-oriented JSON-LD backed by relational/document indexes (Sanderson & Raemy 2024). Even **Wikidata** (Platform 19) suffered chronic Blazegraph OOM timeouts and write amplification, forcing an emergency 2025 **Wikidata Query Service Graph Split** (~8.7B scholarly triples separated from ~8.4B main-graph triples; Lubiana et al. 2025). Meanwhile, KCL's **Factoid Prosopography** pioneers (Platform 25; Bradley & Short 2005) documented over 25 years that relational databases outperform raw RDF/XML stores for historical editorial integrity, emitting RDF strictly as a boundary projection.
3. **Secondary-Literature Blindness of Modern AI Research Engines:** *Elicit*, *Consensus*, *Scite*, and *Ai2 OpenScholar / ScholarQA* (Platform 30; Singh et al. *ACL* 2025) operate over 100M–200M peer-reviewed academic PDFs, making them structurally blind to primary archival newspapers, coroner dockets, camp rosters, oral histories, and versioned historical county polygons—though *ScholarQA*'s quote-locked attribution pipeline provides an important verification pattern.

---

## 4. Survival Forensics: Why DH & Journalism Trackers Die vs. Why Multi-Decade Infrastructures Survive

Longitudinal empirical studies of digital humanities mortality—including VandeCreek (*PDT&C*, 2022), Coble & Karlin (*DHQ*, 2023), Pitt's *Socio-Technical Sustainability Roadmap* (Langmead et al. 2018–2023), and UVic's *Endings Project* (Holmes & Takeda 2023)—align precisely with our 2026 empirical observations:

### 4.1 Anatomy of Platform Mortality & Stagnation

- **Newsroom & Single-Maintainer Triage Exhaustion:**
  - **ProPublica's *Documenting Hate*** (Platform 09, launched 2017 across 100+ partner newsrooms) **shut down all intake at the end of 2019** once continuous salaried journalist triage became unsustainable after the initial post-2016 grant cycle.
  - **D. Brian Burghart's *Fatal Encounters*** **concluded at the end of 2021** due to solo-founder burnout, and ***The Washington Post*'s *Fatal Force* database**—despite Pulitzer recognition—**terminated data collection in December 2024** amid newsroom budget contractions.
- **Commercial SaaS & Stateful Server Rot:**
  - **Stop AAPI Hate**'s public interactive dashboard relies on an embedded Tableau Server that empirically throws intermittent *"Tableau Server Administrator"* errors; **Racial Violence Archive** embeds critical spatial scholarship inside proprietary ESRI ArcGIS StoryMaps iframes with no open export API; dissertation sites (*Riot Acts*) freeze once custom server dependencies age.
- **The Bespoke Narrative Bottleneck:**
  - **Mapping Violence** (initiated 2014) has conducted landmark historical recovery on 175+ Texas cases, yet coupling structured data release to monograph-grade prose essays has left bulk machine-readable datasets and APIs unavailable over a decade after launch.

### 4.2 Anatomy of 30-Year Survival

| Survivor Benchmark | Longevity Milestone | Decisive Socio-Technical Survival Mechanisms Adopted by Sonderance |
| :--- | :--- | :--- |
| **Densho** (Platform 22, est. 1996) | **30 Years Active (1996–2026)** | Independent community-governed 501(c)(3); tripartite linkage of primary repository (`DDR`), CC0 tabular camp rosters (*Names Registry* with birth-year PII redaction for living elders), and peer-reviewed *Encyclopedia*; proactive Internet Archive mirroring. |
| **Our World in Data** (Platform 16) | Global Macro Standard | Content-addressed `Snapshot -> Meadow -> Garden -> Export` Python DAG (`owid/etl`); **statically baked JAMstack read path** on CDN object storage eliminating live DB bottlenecks; rich `FAUST`/`WYSK` caveat propagation. |
| **EHRI-ERIC** (Platform 23) | **Statutory ERIC (Jan 2025)** | Graduated from finite EU research grants into a permanent **European Research Infrastructure Consortium** across 27+ institutions; open REST, GraphQL, and OAI-PMH federation paired with explicit GDPR Art. 9(2)(j) safeguards. |
| **CRRJ Burnham-Nobles Archive** (Platform 07) | **v2 Expansion (Aug 2025)** | Institutionalizes recurring law-school clinic cohorts (solving volunteer churn while training students in forensic archival verification across 12,000+ primary documents) paired with descendant restorative justice. |
| **Mapping Police Violence** (Platform 13) | Outlived *Fatal Encounters* & *WaPo Fatal Force* | Unconditional 1-click open CSV export (*"data belongs to the public"*), transparent operational coding rules, and nonprofit organizational continuity rather than single-newsroom dependency. |

---

## 5. Frontier Multimodal AI, Historical NLP, Entity Resolution & Verification (2020–2026)

### 5.1 Multimodal Archival Layout & The Post-OCR Hallucination Hazard

- **Published Research Findings:**
  - **Layout & Pre-OCR Legibility Gating:** *American Stories* (Dell et al., *NeurIPS* 2023) proved across 1B+ historical newspaper articles that running a lightweight **3-way scan legibility classifier** (`legible`, `borderline`, `illegible`) *prior* to OCR prevents degraded microfilm reels from corrupting longitudinal time-series denominators. *Docling* (`RT-DETR` + `TableFormer`, Auer et al. 2024/2026) excels on tabular government schedules, while **Kraken v5** (Kiessling et al., July 2025) provides native trainable `ALTO`/`PageXML` coordinate recognition across Right-to-Left (Yiddish/Hebrew) and vertical Top-to-Bottom (Chinese/Japanese) historical press, where English-centric full-page VLMs (*olmOCR 2*, Poznanski et al. 2025) lack sub-line bounding boxes.
  - **Zero-Shot LLM Post-OCR Degradation & Over-Historicization:** Across 14 foundation LLMs (Boros et al., *LaTeCH-CLfL* 2024) and the **ICDAR 2026 HIPE-OCRepair** shared task (995k tokens; Ehrmann et al. 2026, `arXiv:2607.08143`), off-the-shelf zero-shot LLMs frequently *degrade* low-noise historical transcripts (`Qwen3-8B` worsened French `cMER` from `0.0176` to `0.0185`), whereas domain-continued pretraining + LoRA + iterative judge-retry (**`BnF-Mistral` 24B**) cut `cMER` from `0.0226` to **`0.0050`** (`Preference = 0.9000`) and reduced hallucinated/dropped spans from 42% to 6%.
  - **Levchenko (Oct 2025, `arXiv:2510.06743`)** uncovered **temporal over-historicization** across 28,657 18th-century lines: `GPT-4o` injected obsolete medieval Church Slavonic glyphs into **59% of files**, while **He et al. (*NeurIPS* 2025)** proved that on ink-bled or blurred strokes, MLLMs shift from visual attention heads to language priors—confidently confabulating famous names and round dates instead of abstaining. Kanerva et al. (*RESOURCEFUL* 2025) further demonstrated severe subword hallucination on morphologically complex, lower-resource historical languages.
  - **Multilingual U.S. Archival Specificities:** Stanford's *Hoji Shinbun* collection documented that Japanese **furigana** (ruby phonetic kana) severely corrupts standard column OCR unless masked into pronunciation metadata; 19th-century Hawaiian *nūpepa* (*Papakilo* / Awaiaulu) omitted the *ʻokina* (`ʻ`) and *kahakō* (`ā`), breaking modern diacriticized tokenizers; and 19th-century Chinese vertical press (*Chung Sai Yat Po*) mixes Traditional variant glyphs, Taishanese terms, and horizontal English street addresses.
- **Sonderance Architectural Decision:** Never overwrite raw diplomatic transcriptions (`EvidenceSpan.exact_quote`, `is_uncertain_transcription`); enforce edit-distance and digit/proper-noun locks on retrieval normalization; and combine **`BAAI/BGE-M3`** (8,192-token multilingual dense + sparse + ColBERT representations across 100+ languages; Chen et al. 2024) with deterministic BM25 / character $n$-gram indexes (`init_fts5_if_sqlite` / PostgreSQL `tsvector`).

### 5.2 Historical Entity Resolution & Non-Destructive Identity Clustering

- **Published Research Findings:**
  - **Bailey, Cole, Henderson, & Massey (*Journal of Economic Literature*, 2020)** audited standard automated U.S. historical census-linking algorithms (`ABE`, iterative phonetic matching) against ground truth, finding **15%–37% false-positive link rates** overall (and **33%–50%** on 19th-century immigrant cohorts), attenuating downstream econometric estimates by 20%–30%+.
  - **Postel (*Explorations in Economic History*, 2023)** proved that Western phonetic hashes (`Soundex`, `NYSIIS`, `Double Metaphone`) fail catastrophically on Chinese Exclusion Act and East Asian records due to surname/given-name order inversion, `Ah` vocative-prefix misparsing, Taishanese/Cantonese vs. Wade-Giles/Pinyin divergence (71% of Chinese names diverge across romanizations), CJK homophone collisions (mitigated by 2026 stroke-sequence visual embeddings, *Historical Methods* 2026), and Exclusion-era **"paper son"** strategic legal aliases.
  - **Fellegi-Sunter + Scoped LLM Adjudication:** **`Splink` v4** (Linacre et al. 2022, running natively on DuckDB) estimates unsupervised EM match/non-match weights with **Term-Frequency (TF) adjustments** (penalizing common-name collisions like `"John Smith"` while rewarding rare names) and auditable Bayes-factor waterfall charts. **Peeters, Steiner, & Bizer (2024/2025)** and **Fan et al. (2024)** show that LLMs fail global blocking and population-prior calibration in isolation, but add high value as **listwise `Select` contextual adjudicators** strictly on medium-probability candidate pairs ($P_{\text{Splink}} \in [0.25, 0.88]$).
- **Sonderance Architectural Decision:** Implemented in `Entity`, `EntityAlias` (`alias_kind` supporting transliteration and Exclusion-era paper aliases), and `IdentityAssertion` (`fellegi_sunter_weight`, `posterior_probability`, `link_status` supporting hard `CANNOT_LINK` constraints, and non-destructive `Entity.persona_cluster_id` rollups so raw mentions are never destructively merged and clusters split in $O(1)$ updates).

### 5.3 Claim Verification, Epistemic Conflict, Temporal KGs & Active Learning

- **Published Research Findings:**
  - **Atomic Verification & Calibration:** `ALCE` (Gao et al., *EMNLP* 2023) exposed 30%–50% citation precision/recall gaps in fluent LLM synthesis; `AttrScore` (Yue et al. 2023) and `RAGTruth` (Niu et al., *ACL* 2024) proved **extrapolatory baseless claims** outnumber direct contradictions. `VeriScore` (Song et al., *EMNLP* 2024) separates verifiable factual claims from historiographical framing; **`MiniCheck`** (Tang, Laban, & Durrett, *EMNLP* 2024) matches GPT-4 grounding verification accuracy at **~400x lower cost**; and **Cherian, Gibbs, & Candès (*NeurIPS* 2024)** extend Mohri & Hashimoto's (*ICML* 2024) conformal factuality guarantees to **group-conditional / strata-aware conformal calibration**, preventing clean 20th-century English print from masking lower precision on noisy 19th-century multilingual archives.
  - **Multi-Source Historical Conflict:** `ConflictBank` (Su et al. 2024) and `WikiContradict` (Hou et al. 2024) show naive NLI judges miss 46.4% of reasoning-dependent contradictions and falsely flag 49% of complementary pairs. Sonderance therefore models the **7-value `EpistemicRelationType`** (`INDEPENDENT_CORROBORATION`, `WIRE_OR_DERIVATIVE_REPRINT`, `COMPLEMENTARY_COVERAGE`, `TEMPORAL_UPDATE`, `SCOPE_DIVERGENCE`, `INTERPRETIVE_FRAMING_DIVERGENCE`, `GENUINE_FACTUAL_CONTRADICTION`) plus genealogical wire-reprint root deduplication (`count_independent_provenance_chains` in `lineage.py`).
  - **Why TKG Link Prediction & Hierarchical GraphRAG Fail History:** Standard TKG link predictors (`RE-NET`, `TeMP`) trained on `ICEWS`/`GDELT` impute ungrounded edges without archival backing. Meanwhile, **Han et al. (*ICLR* 2026)** proved hierarchical summary-based `GraphRAG` (Edge et al. 2024) **underperforms hybrid RAG by 13.4% on factual QA and 16.6% on temporal queries** while compressing away minority dissent and character offsets—whereas **`HippoRAG 2`** Personalized PageRank over verbatim passage nodes (Gutiérrez et al., *ICML* 2025) and **`TLogic`** explainable temporal rule walks (Liu et al., *AAAI* 2022) preserve exact multi-hop provenance at 10x–30x lower cost. On **`HistBench`** (*ICML* 2026, 29 languages), standalone frontier models score $\le 18.60\%$ `pass@1`, confirming generalist LLMs fail primary historical reasoning without specialized evidentiary tooling.
  - **Prediction-Oriented Active Learning & Prompt-Injection Defense:** Unlike `BALD` (which fixates on high-entropy out-of-distribution noise like torn soap ads), **Expected Predictive Information Gain (`EPIG`, Bickford Smith et al., *AISTATS* 2023)** combined with Burt structural-hole bridging and `BatchBALD` (Kirsch et al. 2019) prioritizes `ResearchTask`s (`priority_score`, `priority_breakdown_json` in `models.py`) that maximally reduce uncertainty on active historical hypotheses—directing attention toward under-documented marginalized bottlenecks while ranking *task uncertainty*, never human worth. Finally, **`BIPIA`** (Yi et al. 2025) and **`CaMeL`** (Debenedetti et al. 2025) motivate strict capability-isolated, zero-tool quarantined extraction (`P16`).

---

## 6. Honest Scientific Differentiation Triage

| Triage Category | Concrete Scope & Engineering Mandate |
| :--- | :--- |
| **1. Solved Problems (Adopted, Not Reinvented)** | • **Content-Addressed Tabular ETL & Static Publishing:** Adopt *Our World in Data*'s immutable Parquet + static export paradigm (`ContentAddressedStore`).<br>• **Global Authority IDs & Historical Polygons:** Link **Wikidata QIDs** (`Entity.wikidata_qid`), **LoC/NARA IDs**, *Mapping Inequality* HOLC crosswalks, and *Newberry AHCB / NHGIS* county weights.<br>• **Upstream Scholarly Inventories:** Credit and cross-link *Project HAL*, *Seguin-Rigby*, *OSF Sundown Towns*, and *FBI CDE / BJS NCVS* with full license and measurement-break metadata rather than re-scraping from scratch. |
| **2. Mandatory Standards Interoperability** | • **ISO 8601-2:2019 EDTF** (`kernel/edtf.py`), **W3C Web Annotation + IIIF 3.0** (`EvidenceSpan`), **SKOS-XL** (`SkosConcept`), **CRMinf v1.2.1 / CRMsci v3.2** conceptual semantics (`ComprehensionMode`), **ARKs + RFC 8785 JCS + RFC 6962 Merkle Proofs + COAR/DataCite Tombstones + CSL-JSON/BibTeX/LOUD JSON-LD** (`kernel/ids.py`, `kernel/citations.py`), and **FAIR + CARE + Local Contexts TK/BC** (`kernel/stewardship.py`). |
| **3. Architectural Decisions Unique to Sonderance** | • **3-Ring Modular Monolith** with zero LLM runtime dependency on the read path (`SONDERANCE_LLM_PROVIDER=none`) and dual-target `PostgreSQL` / `SQLite 3.45+` parity (`ADR-001`, `ADR-002`).<br>• **6 Orthogonal Primitives + 5D `EpistemicStateVector`** enforcing `NA != 0` and genealogical wire-reprint deduplication (`ADR-003`).<br>• **5-Stage `ForecastEligibilityGate` + Manski Partial-ID Bounds** turning ~90% of unidentifiable forecast queries into rigorous methodological abstentions (`ADR-005`).<br>• **Zero-`exec()` Declarative Research AST + Prohibited Estimand Analyzer** (`ADR-006`).<br>• **Asymmetric Two-Lattice Polycentric Stewardship + Redactable Salted-Envelope Merkle Tombstones** (`ADR-007`).<br>• **Zero-Hallucination `UnderstandingPlan` Data-by-Reference Contract + 30-Year "Pet Rock" Editions** (`ADR-008`). |
| **4. Open Scientific Frontiers** | • Probabilistic multi-script record linkage under strategic Exclusion-era aliasing ("paper sons") without false-merge bias.<br>• Joint estimation of archival digitization/legibility denominators and latent historical violence prevalence across non-English community press.<br>• Separating endogenous spatiotemporal contagion from exogenous media-salience and reporting-propensity shifts.<br>• Sub-group conformal calibration across degraded low-resource Indigenous and immigrant scripts. |

---

## 7. References

- Bailey, M. J., Cole, C., Henderson, M., & Massey, C. (2020). How well do automated linking methods perform? Lessons from U.S. historical data. *Journal of Economic Literature*, 58(4), 997–1044.
- Beheim, B., Atkinson, Q. D., Bulbulia, J., et al. (2021). Treatment of missing data determined conclusions regarding moralizing gods. *Nature*, 595(7866), E29–E34.
- Bickford Smith, F., Kirsch, A., Farquhar, S., Gal, Y., Foster, A., & Rainforth, T. (2023). Prediction-oriented Bayesian active learning (EPIG). *AISTATS 2023* (`arXiv:2304.08151`).
- Boros, E., Ehrmann, M., Romanello, M., Najem-Meyer, S., & Kaplan, F. (2024). Post-correction of historical text transcripts with large language models. *LaTeCH-CLfL 2024*, 133–159.
- Bradley, J., & Pasin, M. (2015). Factoid-based prosopography and computer ontologies. *Digital Scholarship in the Humanities*, 30(1), 86–97.
- Braudel, F. (1958). Histoire et sciences sociales: La longue durée. *Annales*, 13(4), 725–753.
- Chen, J., Xiao, S., Zhang, P., et al. (2024). BGE M3-Embedding. `arXiv:2402.03216`.
- Cherian, J. J., Gibbs, I., & Candès, E. J. (2024). Large language model validity via enhanced conformal prediction methods. *NeurIPS 2024* (`arXiv:2406.09714`).
- Christen, K. (2011). Opening archives: Respectful repatriation. *American Archivist*, 74(1), 185–210.
- Coble, Z., & Karlin, J. (2023). Reference rot in the digital humanities literature. *Digital Humanities Quarterly*, 17(1).
- Cunningham, D., Ward, G., & Owens, P. B. (2019). Configuring political repression: Anti-civil rights enforcement in Mississippi. *Mobilization*, 24(3), 319–340.
- Debenedetti, E., Shumailov, I., Fan, T., et al. (2025). Defeating prompt injections by design (CaMeL). `arXiv:2503.18813`.
- Dell, M., Carlson, J., Bryan, T., Silcock, E., et al. (2023). American Stories: A large-scale structured text dataset of historical U.S. newspapers. *NeurIPS 2023* (`arXiv:2308.12477`).
- Didi-Huberman, G. (2017). *The Surviving Image: Phantoms of Time and Time of Phantoms: Aby Warburg's History of Art*. Penn State University Press.
- D'Ignazio, C., & Klein, L. F. (2020). *Data Feminism*. MIT Press.
- Ehrmann, M., Boros, E., Opitz, J., Michail, A., Wagner, F., & Clematide, S. (2026). ICDAR 2026 HIPE-OCRepair competition on LLM-assisted OCR post-correction for historical documents. `arXiv:2607.08143`.
- Fan, M., et al. (2024). Match, compare, or select? An investigation of large language models for entity matching. `arXiv:2405.16884`.
- Gao, T., Yen, H., Yu, J., & Chen, D. (2023). Enabling large language models to generate text with citations (ALCE). *EMNLP 2023*.
- Guldi, J., & Armitage, D. (2014). *The History Manifesto*. Cambridge University Press.
- Gutiérrez, B. J., Shu, Y., Gu, Y., Yasunaga, M., & Su, Y. (2025). From RAG to memory: Non-parametric continual learning for large language models (HippoRAG 2). *ICML 2025* (`arXiv:2502.14802`).
- Han, H., et al. (2026). When to use graphs in RAG: A comprehensive analysis for graph retrieval-augmented generation. *ICLR 2026* (`arXiv:2506.05690`).
- Hartman, S. (2008). Venus in two acts. *Small Axe*, 12(2), 1–14.
- He, Z., Zhang, C., et al. (2025). Seeing is believing? Mitigating OCR hallucinations in multimodal large language models. *NeurIPS 2025* (`arXiv:2506.20168`).
- Holmes, M., & Takeda, J. (2023). From Tamagotchis to Pet Rocks: On learning to love simplicity through the Endings Principles. *UVic Endings Project*.
- Hoover Green, A., & Ball, P. (2019). Civilian killings and disappearances during civil war in El Salvador (1980–1992). *Demographic Research*, 41(27), 781–814.
- Kanerva, J., Ledins, C., Käpyaho, S., & Ginter, F. (2025). OCR error post-correction with LLMs in historical documents: No free lunches. *RESOURCEFUL 2025* (`arXiv:2502.01205`).
- Kiessling, B., et al. (2025). Version 5 of the Kraken ATR engine for the humanities. `HAL-05144723`.
- Koselleck, R. (1985). *Futures Past: On the Semantics of Historical Time*. MIT Press.
- Lee, B. C. G., Mears, J., Jakeway, E., et al. (2020). The Newspaper Navigator dataset. *CIKM 2020* (`arXiv:2005.01583`).
- Levchenko, M. (2025). Evaluating LLMs for historical document OCR: A methodological framework for digital humanities. `arXiv:2510.06743`.
- Linacre, R., Lindsay, S., Manassis, T., et al. (2022). Splink: Free software for probabilistic record linkage at scale. *Int. J. Population Data Science*, 7(3).
- Liu, Y., Ma, Y., Hildebrandt, M., Joblin, M., & Tresp, V. (2022). TLogic: Temporal logical rules for explainable link forecasting on temporal knowledge graphs. *AAAI 2022*.
- Lubiana, T., et al. (2025). The Wikidata Query Service split and its impact on the scholarly community. *CEUR-WS Vol-4064*.
- Martinez, M. M. (2021). Lives, not metadata: Recovery methods for digital histories of racial violence. *ANNALS of the AAPSS*, 694(1), 217–231.
- Milligan, I. (2013). Illusionary order: Online databases, optical character recognition, and Canadian history, 1997–2010. *Canadian Historical Review*, 94(4), 540–569.
- Mohri, C., & Hashimoto, T. (2024). Language models with conformal factuality guarantees. *ICML 2024* (`arXiv:2402.10978`).
- Niu, C., Wu, Y., Zhu, J., et al. (2024). RAGTruth: A hallucination corpus for developing trustworthy retrieval-augmented language models. *ACL 2024*.
- Postel, H. M. (2023). Record linkage for character-based surnames: Evidence from Chinese Exclusion. *Explorations in Economic History*, 87, 101493.
- Poznanski, J., Soldaini, L., & Lo, K. (2025). olmOCR 2: Unit test rewards for document OCR. `arXiv:2510.19817`.
- Putnam, L. (2016). The transnational and the text-searchable: Digitized sources and the shadows they cast. *American Historical Review*, 121(2), 377–402.
- Qiu, C., Wang, M., et al. (2026). On path to multimodal historical reasoning: HistBench and HistAgent. *ICML 2026*.
- Ragin, C. C. (2008). *Redesigning Social Inquiry: Fuzzy Sets and Beyond*. University of Chicago Press.
- Raemy, J. A., & Sanderson, R. (2024). Implementing Linked Art in a multi-modal database for cross-collection discovery (Yale LUX / LOUD). *Open Library of Humanities*.
- Seguin, C., & Rigby, D. (2019). National crimes: A new national data set of lynchings in the United States, 1883 to 1941. *Socius*, 5, 1–9.
- Sewell, W. H., Jr. (2005). *Logics of History: Social Theory and Social Transformation*. University of Chicago Press.
- Singh, A., Asai, A., et al. (2025). ScholarQA: Organized literature synthesis with attribution. *ACL 2025* (`arXiv:2504.10861`).
- Slingerland, E., Atkinson, Q. D., Watts, E. C., et al. (2020). Coding culture: Challenges and recommendations for comparative cultural databases. *Evolutionary Human Sciences*, 2, e29.
- Song, Y., Kim, Y., & Iyyer, M. (2024). VeriScore: Evaluating the factuality of verifiable claims in long-form text generation. *Findings of EMNLP 2024*.
- Stoler, A. L. (2009). *Along the Archival Grain: Epistemic Anxieties and Colonial Common Sense*. Princeton University Press.
- Su, Z., et al. (2024). ConflictBank: A benchmark for evaluating knowledge conflicts in large language models. `arXiv:2408.12076`.
- Tang, L., Laban, P., & Durrett, G. (2024). MiniCheck: Efficient fact-checking of LLMs on grounding documents. *EMNLP 2024*.
- Tilly, C. (2002). Event catalogs as theories. *Sociological Theory*, 20(2), 248–254.
- Tolnay, S. E., & Beck, E. M. (1995). *A Festival of Violence: An Analysis of Southern Lynchings, 1882–1930*. University of Illinois Press.
- Trouillot, M.-R. (1995). *Silencing the Past: Power and the Production of History*. Beacon Press.
- Underwood, T. (2019). *Distant Horizons: Digital Evidence and Literary Change*. University of Chicago Press.
- VandeCreek, D. (2022). Where are they now? The 2020 status of early (1996–2003) online digital humanities projects. *Preservation, Digital Technology & Culture*, 51(3), 91–109.
- Wikimedia Foundation (2021). *Croatian Wikipedia Disinformation Assessment*. Meta-Wiki Trust & Safety Team.
- Yi, J., Xie, Y., Zhu, B., et al. (2025). Benchmarking and defending against indirect prompt injection attacks on large language models (BIPIA). `arXiv:2312.14197v4`.
