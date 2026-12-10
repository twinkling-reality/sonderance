import type { SentinelMode } from '../components/canvas/SentinelCanvas'
import type { DisclosureDepth, QueryModality } from '../generated/contracts'

export type InquiryFacet =
  | 'All'
  | 'Cross-Community'
  | 'Asian American'
  | 'Black'
  | 'Indigenous'
  | 'Latino'
  | 'Faith & Coalitions'
  | 'Quantitative'

export const INQUIRY_FACETS: ReadonlyArray<InquiryFacet> = [
  'All',
  'Cross-Community',
  'Asian American',
  'Black',
  'Indigenous',
  'Latino',
  'Faith & Coalitions',
  'Quantitative',
]

export type SpecialtyVisualKind =
  | 'plan_blocks'
  | 'r3_firewall'
  | 'honest_did_causal'
  | 'dual_modality_gap'
  | 'albers_spatial_lisa'
  | 'mse_capture_recapture'
  | 'eb_shrinkage'
  | 'corpus_stratification'

export interface CaseInquiryItem {
  id: string
  domId?: string
  testId?: string
  featuredInAll?: boolean
  facets: ReadonlyArray<Exclude<InquiryFacet, 'All'>>
  sentinelMode: SentinelMode
  modality: QueryModality
  visualKind: SpecialtyVisualKind
  question: string
  shortMeta: string
  queryText: string
  defaultDepth: DisclosureDepth
  preferEntityMatch?: string
  preferRunMethod?: string
  preferDatasetSlug?: string
  preferAbstainedForecast?: boolean
  r3MatchKeyword?: string
}

/**
 * Plain-human-language progressive inquiry catalog surfacing all 32+ backend entities
 * across curated_corpus.py and multi_community_editions.py plus all live quantitative
 * visual-grammar modalities.
 */
export const CASE_INQUIRIES: ReadonlyArray<CaseInquiryItem> = [
  {
    id: 'inq-rock-springs-chrono',
    domId: 'exemplar-chronological-btn',
    featuredInAll: true,
    facets: ['Asian American', 'Indigenous'],
    sentinelMode: 'human',
    modality: 'chronological',
    visualKind: 'plan_blocks',
    question:
      'What happened at Rock Springs in 1885, and how did the 1887 diplomatic indemnity respond?',
    shortMeta: '1885–1887 — WY',
    queryText:
      'Reconstruct the verified chronology of the September 2, 1885 Rock Springs Massacre and subsequent Congressional indemnity under 24 Stat. 411.',
    defaultDepth: 'contextual',
    preferEntityMatch: 'rock springs',
  },
  {
    id: 'inq-jacky-liang-2026',
    testId: 'question-jacky-liang-2026',
    featuredInAll: true,
    facets: ['Cross-Community', 'Asian American'],
    sentinelMode: 'human',
    modality: 'relational',
    visualKind: 'r3_firewall',
    question:
      'What is verified in the 2026 Brooklyn killing of chef Jie Cai “Jacky” Liang, why did charges split across three courts, and what did cross-community coalitions state?',
    shortMeta: '2026 — R3 — Brooklyn NY',
    queryText:
      'Examine the verified facts, New York Penal Law § 10.00 jurisdictional split, cross-community solidarity statements, Brooklyn DA § 485.05 bias-enhancement determination, and institutional lineage connecting the 2026 Killing of Jie Cai "Jacky" Liang with Vincent Chin (1982) and state language-access statutes.',
    defaultDepth: 'contextual',
    preferEntityMatch: 'jacky',
    r3MatchKeyword: 'liang',
  },
  {
    id: 'inq-eo9066-lineage',
    domId: 'exemplar-relational-btn',
    featuredInAll: true,
    facets: ['Asian American'],
    sentinelMode: 'human',
    modality: 'relational',
    visualKind: 'plan_blocks',
    question:
      'How do Executive Order 9066, Topaz, Fred Korematsu, Mitsuye Endo, and the 1988 Civil Liberties Act connect?',
    shortMeta: '1942–1988 — Provenance DAG',
    queryText:
      'Trace documented institutional and legal lineage connecting Executive Order 9066, Topaz War Relocation Center, Fred Korematsu, Ex parte Mitsuye Endo, and the Civil Liberties Act of 1988.',
    defaultDepth: 'contextual',
    preferEntityMatch: 'executive order 9066',
  },
  {
    id: 'inq-fort-bridger-spatial',
    domId: 'exemplar-spatial-btn',
    featuredInAll: true,
    facets: ['Indigenous', 'Cross-Community'],
    sentinelMode: 'human',
    modality: 'spatial',
    visualKind: 'plan_blocks',
    question:
      'How do 1868 Fort Bridger Shoshone-Bannock treaty lands overlap the Wyoming coal corridor without false exact pins?',
    shortMeta: '1868–1885 — Albers Gazetteer',
    queryText:
      'Map historical spatial precision tiers and diachronic 1868 Fort Bridger Indigenous treaty boundaries overlapping Sweetwater County, Wyoming Territory.',
    defaultDepth: 'contextual',
    preferEntityMatch: 'eastern shoshone',
  },
  {
    id: 'inq-tulsa-1921-mse',
    testId: 'question-tulsa-1921-mse',
    featuredInAll: true,
    facets: ['Black', 'Quantitative'],
    sentinelMode: 'sphere',
    modality: 'chronological',
    visualKind: 'mse_capture_recapture',
    question:
      'Why do official counts understate massacre casualties in Tulsa (1921), Elaine (1919), and Rock Springs (1885)?',
    shortMeta: '1885–1921 — HRDAG MSE',
    queryText:
      'Examine multi-list archival casualty documentation and HRDAG K=3 capture-recapture dark-figure bounds across the 1921 Tulsa Race Massacre, 1919 Elaine Massacre, and 1885 Rock Springs Massacre.',
    defaultDepth: 'contextual',
    preferEntityMatch: 'tulsa',
    preferRunMethod: 'MSE_CAPTURE_RECAPTURE',
    preferDatasetSlug: 'historical-massacre-multilist-mse-panel',
  },
  {
    id: 'inq-causal-honest-did',
    domId: 'exemplar-statistical_causal-btn',
    testId: 'question-honest-did',
    featuredInAll: true,
    facets: ['Quantitative', 'Cross-Community'],
    sentinelMode: 'sphere',
    modality: 'statistical_causal',
    visualKind: 'honest_did_causal',
    question:
      'Do state multi-lingual civil-rights reporting & audit statutes improve agency compliance, and how robust is the effect to parallel-trends violations?',
    shortMeta: '2010–2023 — DiD & HonestDiD',
    queryText:
      'Evaluate staggered causal effects of state multi-lingual civil-rights reporting and NIBRS audit statutes via Callaway-Sant’Anna DiD and Rambachan-Roth HonestDiD breakdown bounds.',
    defaultDepth: 'scholarly',
    preferRunMethod: 'CALLAWAY_SANTANNA_DID',
    preferDatasetSlug: 'state-civil-rights-reporting-policy-panel',
  },
  {
    id: 'inq-dual-modality-gap',
    testId: 'question-dual-modality-gap',
    featuredInAll: true,
    facets: ['Quantitative'],
    sentinelMode: 'sphere',
    modality: 'statistical_causal',
    visualKind: 'dual_modality_gap',
    question:
      'Why is there a ~30× gap between BJS NCVS household victimization surveys and FBI police-recorded hate-crime counts?',
    shortMeta: '1870–2024 — Dual-Modality',
    queryText:
      'Compare BJS NCVS household probability-survey bias victimization estimates against FBI UCR/NIBRS police-recorded counts alongside 1870–2020 U.S. Census racial-taxonomy discontinuities.',
    defaultDepth: 'contextual',
    preferRunMethod: 'PELT_BREAKS',
    preferDatasetSlug: 'dual-modality-fbi-cde-bjs-ncvs-national',
  },
  {
    id: 'inq-forecast-abstention',
    domId: 'exemplar-forecast_or_abstention-btn',
    featuredInAll: true,
    facets: ['Quantitative'],
    sentinelMode: 'sphere',
    modality: 'forecast_or_abstention',
    visualKind: 'plan_blocks',
    question:
      'Why does Sonderance refuse to forecast 2027–2030 police-reported bias counts and output Manski bounds instead?',
    shortMeta: '2027–2030 — 5-Gate Abstention',
    queryText:
      'Project 2027–2030 annual police-recorded bias incident counts and evaluate 5-Stage ForecastEligibilityGate identifiability with Manski partial-identification fallback bounds.',
    defaultDepth: 'contextual',
    preferAbstainedForecast: true,
  },
  {
    id: 'inq-albers-spatial-lisa',
    testId: 'question-albers-lisa',
    facets: ['Quantitative'],
    sentinelMode: 'sphere',
    modality: 'spatial',
    visualKind: 'albers_spatial_lisa',
    question:
      'Where do state police bias-reporting rates cluster across all 50 states and D.C., and how did the 2021 NIBRS transition distort coverage?',
    shortMeta: '50 States + D.C. — Moran’s I & LISA',
    queryText:
      'Evaluate Cliff-Ord Global Moran’s I, BH-FDR Anselin LISA spatial clusters, Connecticut 2022 planning-region FIPS guards, and 2021 FBI NIBRS agency participation coverage across all 50 states and D.C.',
    defaultDepth: 'contextual',
    preferRunMethod: 'SPATIAL_MORAN',
    preferDatasetSlug: 'us-50state-nibrs-coverage-and-spatial-panel',
  },
  {
    id: 'inq-corpus-stratification-audit',
    testId: 'question-corpus-stratification',
    facets: ['Quantitative', 'Cross-Community'],
    sentinelMode: 'sphere',
    modality: 'statistical_causal',
    visualKind: 'corpus_stratification',
    question:
      'How does Sonderance audit selection bias across 90 stratified cases, non-lethal harm balance, and multi-channel HRDAG dark figures?',
    shortMeta: '90 Cases — Stratification & MSE',
    queryText:
      'Audit multi-factor corpus stratification across scale strata, lethal versus non-lethal harm mechanisms, archival missingness regimes, Shannon evenness, and 2-/3-channel HRDAG MSE capture-recapture projections.',
    defaultDepth: 'contextual',
    preferRunMethod: 'MSE_CAPTURE_RECAPTURE',
  },
  {
    id: 'inq-rock-springs-dispute',
    domId: 'exemplar-evidentiary_dispute-btn',
    facets: ['Asian American', 'Quantitative'],
    sentinelMode: 'human',
    modality: 'evidentiary_dispute',
    visualKind: 'plan_blocks',
    question:
      'Why did Sept. 3 telegraph wire reprints report 15 dead at Rock Springs while the Chinese Legation memorial named 28?',
    shortMeta: '1885 — Wire Reprint Collapse',
    queryText:
      'Compare competing primary casualty accounts of the 1885 Rock Springs Massacre: Sept. 3 wire dispatches reporting 15 killed versus the Chinese Legation memorial enumerating 28 killed.',
    defaultDepth: 'scholarly',
    preferEntityMatch: 'rock springs',
  },
  {
    id: 'inq-vincent-chin-1982',
    testId: 'question-vincent-chin-1982',
    facets: ['Asian American', 'Cross-Community'],
    sentinelMode: 'human',
    modality: 'relational',
    visualKind: 'r3_firewall',
    question:
      'How did the 1982 killing of Vincent Chin expose the gap between state sentencing and federal civil-rights prosecution?',
    shortMeta: '1982–1987 — MI / OH',
    queryText:
      'Trace the documented state plea, federal 18 U.S.C. § 245 prosecution, appellate reversal in United States v. Ebens, and pan-Asian coalition lineage from the 1982 Killing of Vincent Chin.',
    defaultDepth: 'contextual',
    preferEntityMatch: 'vincent chin',
  },
  {
    id: 'inq-la-massacre-1871',
    facets: ['Asian American'],
    sentinelMode: 'human',
    modality: 'chronological',
    visualKind: 'plan_blocks',
    question:
      'What does the primary record establish about the October 1871 Los Angeles Chinese Massacre and its appellate reversal?',
    shortMeta: '1871–1873 — Los Angeles CA',
    queryText:
      'Reconstruct primary coroner, press, and California Supreme Court records documenting the 1871 Los Angeles Chinese Massacre.',
    defaultDepth: 'contextual',
    preferEntityMatch: '1871 los angeles',
  },
  {
    id: 'inq-exclusion-1882',
    facets: ['Asian American'],
    sentinelMode: 'human',
    modality: 'relational',
    visualKind: 'plan_blocks',
    question:
      'How did the Chinese Exclusion Act of 1882 (22 Stat. 58) reshape federal immigration enforcement and local expulsions?',
    shortMeta: '1882 — 22 Stat. 58',
    queryText:
      'Trace the statutory provisions and documented downstream expulsions linked to the Chinese Exclusion Act of 1882 (22 Stat. 58).',
    defaultDepth: 'contextual',
    preferEntityMatch: 'chinese exclusion act',
  },
  {
    id: 'inq-tacoma-seattle-1885',
    facets: ['Asian American'],
    sentinelMode: 'human',
    modality: 'spatial',
    visualKind: 'plan_blocks',
    question:
      'How were Chinese residents forcibly expelled from Tacoma and Seattle in 1885–1886 despite federal troops?',
    shortMeta: '1885–1886 — WA Territory',
    queryText:
      'Map and document the 1885–1886 Tacoma Method and Seattle anti-Chinese expulsions in Washington Territory.',
    defaultDepth: 'contextual',
    preferEntityMatch: 'tacoma',
  },
  {
    id: 'inq-yick-wo-1886',
    facets: ['Asian American', 'Cross-Community'],
    sentinelMode: 'human',
    modality: 'relational',
    visualKind: 'plan_blocks',
    question:
      'How did Yick Wo v. Hopkins (1886) establish that facially neutral laws enforced with an “evil eye” violate equal protection?',
    shortMeta: '1886 — 118 U.S. 356',
    queryText:
      'Examine Yick Wo v. Hopkins, 118 U.S. 356 (1886), and its Fourteenth Amendment equal-protection lineage.',
    defaultDepth: 'contextual',
    preferEntityMatch: 'yick wo',
  },
  {
    id: 'inq-wong-kim-ark-1898',
    facets: ['Asian American', 'Cross-Community'],
    sentinelMode: 'human',
    modality: 'relational',
    visualKind: 'plan_blocks',
    question:
      'How did United States v. Wong Kim Ark (1898) anchor Fourteenth Amendment birthright citizenship across all communities?',
    shortMeta: '1898 — 169 U.S. 649',
    queryText:
      'Examine United States v. Wong Kim Ark, 169 U.S. 649 (1898), and its documented constitutional grounding in the Fourteenth Amendment.',
    defaultDepth: 'contextual',
    preferEntityMatch: 'wong kim ark',
  },
  {
    id: 'inq-gong-lum-1927',
    facets: ['Asian American', 'Black', 'Cross-Community'],
    sentinelMode: 'human',
    modality: 'relational',
    visualKind: 'plan_blocks',
    question:
      'Why did the Supreme Court uphold Jim Crow school exclusion of Martha Lum in Gong Lum v. Rice (1927)?',
    shortMeta: '1927 — Bolivar County MS',
    queryText:
      'Trace Gong Lum v. Rice, 275 U.S. 78 (1927), Martha Lum, and how Bolivar County Mississippi school segregation intersected with Jim Crow constitutional doctrine.',
    defaultDepth: 'contextual',
    preferEntityMatch: 'gong lum',
  },
  {
    id: 'inq-topaz-korematsu-endo',
    facets: ['Asian American'],
    sentinelMode: 'human',
    modality: 'chronological',
    visualKind: 'plan_blocks',
    question:
      'How did Topaz War Relocation Center, Ex parte Endo (1944), Fred Korematsu’s 1983 coram nobis vacatur, and the 1988 Civil Liberties Act unfold?',
    shortMeta: '1942–1988 — Millard UT / CA',
    queryText:
      'Reconstruct the chronological record across Topaz War Relocation Center, Fred Toyosaburo Korematsu, Ex parte Mitsuye Endo, and the Civil Liberties Act of 1988.',
    defaultDepth: 'contextual',
    preferEntityMatch: 'korematsu',
  },
  {
    id: 'inq-elaine-1919',
    facets: ['Black'],
    sentinelMode: 'human',
    modality: 'chronological',
    visualKind: 'plan_blocks',
    question:
      'How did the 1919 Elaine Massacre of Black sharecroppers in Arkansas lead to Moore v. Dempsey (1923)?',
    shortMeta: '1919–1923 — Phillips County AR',
    queryText:
      'Reconstruct the documented chronology of the 1919 Elaine Massacre in Phillips County, Arkansas, and federal habeas review in Moore v. Dempsey, 261 U.S. 86 (1923).',
    defaultDepth: 'contextual',
    preferEntityMatch: 'elaine',
  },
  {
    id: 'inq-kkk-act-1871',
    facets: ['Black', 'Cross-Community'],
    sentinelMode: 'human',
    modality: 'relational',
    visualKind: 'plan_blocks',
    question:
      'How did the Third Enforcement Act of 1871 (17 Stat. 13) create federal civil-rights enforcement against racial terror?',
    shortMeta: '1871 — 17 Stat. 13',
    queryText:
      'Examine the Ku Klux Klan / Third Enforcement Act of 1871 (17 Stat. 13) and its structural lineage to federal civil-rights statutes.',
    defaultDepth: 'contextual',
    preferEntityMatch: 'third enforcement act',
  },
  {
    id: 'inq-brown-1954',
    facets: ['Black', 'Cross-Community'],
    sentinelMode: 'human',
    modality: 'relational',
    visualKind: 'plan_blocks',
    question:
      'How did Brown v. Board of Education (1954) dismantle the “separate but equal” school doctrine upheld in Gong Lum and challenged in Mendez?',
    shortMeta: '1954 — 347 U.S. 483',
    queryText:
      'Trace the documented legal lineage connecting Brown v. Board of Education, 347 U.S. 483 (1954), Mendez v. Westminster, and Gong Lum v. Rice.',
    defaultDepth: 'contextual',
    preferEntityMatch: 'brown v. board',
  },
  {
    id: 'inq-loving-1967',
    facets: ['Black', 'Cross-Community'],
    sentinelMode: 'human',
    modality: 'relational',
    visualKind: 'plan_blocks',
    question:
      'How did Loving v. Virginia (1967) invalidate racial anti-miscegenation statutes under the Fourteenth Amendment?',
    shortMeta: '1967 — 388 U.S. 1',
    queryText:
      'Examine Loving v. Virginia, 388 U.S. 1 (1967), and its documented Fourteenth Amendment Equal Protection and Due Process foundation.',
    defaultDepth: 'contextual',
    preferEntityMatch: 'loving v. virginia',
  },
  {
    id: 'inq-freedmen-1866',
    facets: ['Indigenous', 'Black', 'Cross-Community'],
    sentinelMode: 'human',
    modality: 'spatial',
    visualKind: 'plan_blocks',
    question:
      'What did the 1866 Cherokee and Creek Reconstruction Treaties (14 Stat. 799) guarantee for Freedmen citizenship?',
    shortMeta: '1866 — Indian Territory',
    queryText:
      'Examine the 1866 Cherokee & Creek Freedmen Treaty Citizenship (14 Stat. 799) obligations and overlapping Indian Territory geography.',
    defaultDepth: 'contextual',
    preferEntityMatch: 'cherokee & creek freedmen',
  },
  {
    id: 'inq-boarding-schools',
    facets: ['Indigenous'],
    sentinelMode: 'human',
    modality: 'chronological',
    visualKind: 'plan_blocks',
    question:
      'What does the Department of the Interior investigative record establish about the Federal Indian Boarding School System (1819–1969)?',
    shortMeta: '1819–1969 — 408+ Schools',
    queryText:
      'Reconstruct the documented federal archival record of the Federal Indian Boarding School System (1819-1969) with community stewardship protocols.',
    defaultDepth: 'contextual',
    preferEntityMatch: 'boarding school',
  },
  {
    id: 'inq-guadalupe-hidalgo-1848',
    facets: ['Latino', 'Indigenous'],
    sentinelMode: 'human',
    modality: 'spatial',
    visualKind: 'plan_blocks',
    question:
      'How did the 1848 Treaty of Guadalupe Hidalgo (9 Stat. 922) define citizenship and land-grant rights across the Southwest borderlands?',
    shortMeta: '1848 — 9 Stat. 922',
    queryText:
      'Map and examine the Treaty of Guadalupe Hidalgo (1848, 9 Stat. 922) territorial boundaries and citizenship provisions.',
    defaultDepth: 'contextual',
    preferEntityMatch: 'guadalupe hidalgo',
  },
  {
    id: 'inq-bracero-1942',
    facets: ['Latino'],
    sentinelMode: 'human',
    modality: 'chronological',
    visualKind: 'plan_blocks',
    question:
      'How did the Bracero Program (1942–1964, Pub. L. 82-78) structure bilateral agricultural labor and wage withholdings?',
    shortMeta: '1942–1964 — Pub. L. 82-78',
    queryText:
      'Examine the statutory history and documented labor conditions of the Bracero Program Statutory Regime (1942-1964, Pub. L. 82-78).',
    defaultDepth: 'contextual',
    preferEntityMatch: 'bracero',
  },
  {
    id: 'inq-mendez-1947',
    facets: ['Latino', 'Cross-Community'],
    sentinelMode: 'human',
    modality: 'relational',
    visualKind: 'plan_blocks',
    question:
      'How did Mendez v. Westminster (1946–1947) unite Latino, Black, Jewish, and Japanese American amicus briefs before Brown?',
    shortMeta: '1946–1947 — Orange County CA',
    queryText:
      'Trace Mendez v. Westminster School District (1946/1947) and its multi-community amicus coalition connecting to Brown v. Board of Education.',
    defaultDepth: 'contextual',
    preferEntityMatch: 'mendez v. westminster',
  },
  {
    id: 'inq-hernandez-1954',
    facets: ['Latino', 'Cross-Community'],
    sentinelMode: 'human',
    modality: 'relational',
    visualKind: 'plan_blocks',
    question:
      'How did Hernandez v. Texas (1954) establish Fourteenth Amendment jury-exclusion protection beyond a two-class racial binary?',
    shortMeta: '1954 — 347 U.S. 475',
    queryText:
      'Examine Hernandez v. Texas, 347 U.S. 475 (1954), and its Fourteenth Amendment Equal Protection doctrine.',
    defaultDepth: 'contextual',
    preferEntityMatch: 'hernandez v. texas',
  },
  {
    id: 'inq-rosenwald-schools',
    facets: ['Faith & Coalitions', 'Black', 'Cross-Community'],
    sentinelMode: 'human',
    modality: 'chronological',
    visualKind: 'plan_blocks',
    question:
      'How did Booker T. Washington, Julius Rosenwald, and Black rural communities build nearly 5,000 schools across the Jim Crow South?',
    shortMeta: '1912–1932 — 15 States',
    queryText:
      'Reconstruct the documented history of the Booker T. Washington & Julius Rosenwald Rural Schools Coalition and local Black community matching contributions.',
    defaultDepth: 'contextual',
    preferEntityMatch: 'rosenwald',
  },
  {
    id: 'inq-hbcu-refugee-scholars',
    facets: ['Faith & Coalitions', 'Black', 'Cross-Community'],
    sentinelMode: 'human',
    modality: 'relational',
    visualKind: 'plan_blocks',
    question:
      'How did Southern HBCUs shelter Jewish refugee scholars fleeing Nazi Germany between 1933 and 1955?',
    shortMeta: '1933–1955 — HBCU Solidarity',
    queryText:
      'Trace the documented cross-community academic solidarity of Refugee Holocaust Scholars at Southern HBCUs (1933-1955).',
    defaultDepth: 'contextual',
    preferEntityMatch: 'refugee holocaust scholars',
  },
  {
    id: 'inq-shelley-kraemer-1948',
    facets: ['Faith & Coalitions', 'Black', 'Cross-Community'],
    sentinelMode: 'human',
    modality: 'relational',
    visualKind: 'plan_blocks',
    question:
      'How did Shelley v. Kraemer (1948) end judicial enforcement of racially restrictive housing covenants across Black, Jewish, and Asian families?',
    shortMeta: '1948 — 334 U.S. 1',
    queryText:
      'Examine Shelley v. Kraemer, 334 U.S. 1 (1948), and the cross-community civil-rights coalition challenging racially restrictive property covenants.',
    defaultDepth: 'contextual',
    preferEntityMatch: 'shelley v. kraemer',
  },
  {
    id: 'inq-fourteenth-amendment',
    facets: ['Cross-Community'],
    sentinelMode: 'human',
    modality: 'relational',
    visualKind: 'plan_blocks',
    question:
      'How does the Fourteenth Amendment connect Yick Wo, Wong Kim Ark, Mendez, Hernandez, Shelley, Brown, and Loving in one verified legal graph?',
    shortMeta: '1868–1967 — Constitutional Hub',
    queryText:
      'Trace the verified multi-community constitutional lineage anchored in the Fourteenth Amendment Citizenship & Equal Protection Clause.',
    defaultDepth: 'contextual',
    preferEntityMatch: 'fourteenth amendment',
  },
  {
    id: 'inq-shepard-byrd-2023',
    facets: ['Faith & Coalitions', 'Cross-Community'],
    sentinelMode: 'human',
    modality: 'relational',
    visualKind: 'r3_firewall',
    question:
      'How does Sonderance’s R3 firewall separate charging instruments, alleged motives, and adjudicated findings in 18 U.S.C. § 249 cases?',
    shortMeta: '2023 — R3 — 18 U.S.C. § 249',
    queryText:
      'Inspect the quadripartite legal-vs-lived-event firewall for the 2023 Federal 18 U.S.C. § 249 Public Accountability Adjudication Exemplar.',
    defaultDepth: 'contextual',
    preferEntityMatch: '249',
    r3MatchKeyword: '249',
  },
  {
    id: 'inq-eb-small-area',
    facets: ['Quantitative'],
    sentinelMode: 'sphere',
    modality: 'statistical_causal',
    visualKind: 'eb_shrinkage',
    question:
      'Why do small rural counties distort raw per-capita hate-crime rankings, and how does Empirical Bayes shrinkage stabilize them?',
    shortMeta: '1990–2020 — Empirical Bayes',
    queryText:
      'Stabilize noisy small-denominator county rates across Millard, Phillips, and Sweetwater Counties via Clayton-Kaldor Poisson-Gamma Empirical Bayes shrinkage.',
    defaultDepth: 'scholarly',
    preferRunMethod: 'EB_SHRINKAGE',
    preferDatasetSlug: 'multi-decade-county-census-denominator-panel',
  },
]
