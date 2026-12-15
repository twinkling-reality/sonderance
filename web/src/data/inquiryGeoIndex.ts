import { CASE_INQUIRIES, type CaseInquiryItem } from './caseInquiries'

export interface InquiryGeoAnchor {
  inquiryId: string
  lon: number
  lat: number
  regionLabel: string
  stateAbbr: string
  eraLabel: string
  uncertaintyRadiusMeters: number
  precisionTier: string
  plainSummary: string
  connectedInquiryIds: readonly string[]
}

export interface SpatialLineageArc {
  id: string
  fromInquiryId: string
  toInquiryId: string
  from: [number, number]
  to: [number, number]
  relationLabel: string
  category: 'constitutional' | 'coalition' | 'exclusion' | 'quantitative'
}

export const INQUIRY_GEO_ANCHORS: Readonly<Record<string, InquiryGeoAnchor>> = {
  'inq-rock-springs-chrono': {
    inquiryId: 'inq-rock-springs-chrono',
    lon: -109.2029,
    lat: 41.5875,
    regionLabel: 'Sweetwater County, WY',
    stateAbbr: 'WY',
    eraLabel: '1885–1887',
    uncertaintyRadiusMeters: 22000,
    precisionTier: 'COUNTY_OR_ADMIN_DISTRICT_POLYGON',
    plainSummary:
      'Union Pacific coal-camp massacre of Chinese miners in Wyoming Territory, local grand jury no-bill, and 1887 Congressional diplomatic indemnity (24 Stat. 411).',
    connectedInquiryIds: [
      'inq-fort-bridger-spatial',
      'inq-tacoma-seattle-1885',
      'inq-exclusion-1882',
      'inq-rock-springs-dispute',
    ],
  },
  'inq-jacky-liang-2026': {
    inquiryId: 'inq-jacky-liang-2026',
    lon: -73.997,
    lat: 40.635,
    regionLabel: 'Bensonhurst / Brooklyn, NY',
    stateAbbr: 'NY',
    eraLabel: '2026 · R3',
    uncertaintyRadiusMeters: 8500,
    precisionTier: 'MUNICIPAL_NEIGHBORHOOD_HALO',
    plainSummary:
      'Contemporary R3 firewall separating the documented killing of chef Jie Cai “Jacky” Liang, three-court juvenile/adult tracks under NY Penal Law § 10.00, coalition statements, and § 485.05 determinations.',
    connectedInquiryIds: [
      'inq-vincent-chin-1982',
      'inq-shepard-byrd-2023',
      'inq-dual-modality-gap',
    ],
  },
  'inq-eo9066-lineage': {
    inquiryId: 'inq-eo9066-lineage',
    lon: -112.771,
    lat: 39.415,
    regionLabel: 'Topaz / Millard County, UT',
    stateAbbr: 'UT',
    eraLabel: '1942–1988',
    uncertaintyRadiusMeters: 28000,
    precisionTier: 'CAMP_PERIMETER_POLYGON',
    plainSummary:
      'Institutional lineage connecting Executive Order 9066, Topaz War Relocation Center, Ex parte Endo, Korematsu coram nobis vacatur, and the 1988 Civil Liberties Act.',
    connectedInquiryIds: [
      'inq-topaz-korematsu-endo',
      'inq-mendez-1947',
      'inq-fourteenth-amendment',
    ],
  },
  'inq-fort-bridger-spatial': {
    inquiryId: 'inq-fort-bridger-spatial',
    lon: -110.38,
    lat: 41.32,
    regionLabel: '1868 Fort Bridger Treaty Lands, WY',
    stateAbbr: 'WY',
    eraLabel: '1868–1885',
    uncertaintyRadiusMeters: 75000,
    precisionTier: 'TREATY_TERRITORIAL_POLYGON',
    plainSummary:
      'Diachronic 1868 Eastern Shoshone and Bannock treaty boundaries overlapping the Wyoming coal corridor, rendered with uncertainty halos rather than false pins.',
    connectedInquiryIds: ['inq-rock-springs-chrono', 'inq-boarding-schools'],
  },
  'inq-tulsa-1921-mse': {
    inquiryId: 'inq-tulsa-1921-mse',
    lon: -95.989,
    lat: 36.159,
    regionLabel: 'Greenwood / Tulsa, OK',
    stateAbbr: 'OK',
    eraLabel: '1885–1921',
    uncertaintyRadiusMeters: 16000,
    precisionTier: 'MUNICIPAL_DISTRICT_HALO',
    plainSummary:
      'Multi-list archival capture-recapture (HRDAG K=3 MSE) showing why single official counts understate casualties across Tulsa (1921), Elaine (1919), and Rock Springs (1885).',
    connectedInquiryIds: [
      'inq-elaine-1919',
      'inq-freedmen-1866',
      'inq-rock-springs-chrono',
    ],
  },
  'inq-causal-honest-did': {
    inquiryId: 'inq-causal-honest-did',
    lon: -87.6298,
    lat: 41.8781,
    regionLabel: 'Multi-State Policy Panel (US)',
    stateAbbr: 'IL',
    eraLabel: '2010–2023',
    uncertaintyRadiusMeters: 120000,
    precisionTier: 'STATE_AGGREGATE_PANEL',
    plainSummary:
      'Callaway–Sant’Anna staggered DiD and central-line-free Rambachan–Roth HonestDiD breakdown bounds evaluating state multi-lingual reporting & audit statutes.',
    connectedInquiryIds: ['inq-dual-modality-gap', 'inq-albers-spatial-lisa'],
  },
  'inq-dual-modality-gap': {
    inquiryId: 'inq-dual-modality-gap',
    lon: -77.0369,
    lat: 38.9072,
    regionLabel: 'National Federal Statistical Frame (DC)',
    stateAbbr: 'DC',
    eraLabel: '1870–2024',
    uncertaintyRadiusMeters: 95000,
    precisionTier: 'NATIONAL_STATISTICAL_FRAME',
    plainSummary:
      'Why BJS NCVS household surveys detect ~30× more bias victimizations than voluntary FBI UCR/NIBRS police logs, alongside 1870–2022 Census taxonomy breaks.',
    connectedInquiryIds: [
      'inq-forecast-abstention',
      'inq-albers-spatial-lisa',
      'inq-causal-honest-did',
    ],
  },
  'inq-forecast-abstention': {
    inquiryId: 'inq-forecast-abstention',
    lon: -98.5795,
    lat: 39.8283,
    regionLabel: 'National 5-Gate Eligibility Frame (US)',
    stateAbbr: 'KS',
    eraLabel: '2027–2030',
    uncertaintyRadiusMeters: 150000,
    precisionTier: 'NATIONAL_IDENTIFICATION_BOUNDS',
    plainSummary:
      'Why Sonderance refuses point forecasts on unanchored police counts and renders central-line-free Manski partial-identification brackets instead.',
    connectedInquiryIds: ['inq-dual-modality-gap', 'inq-corpus-stratification-audit'],
  },
  'inq-albers-spatial-lisa': {
    inquiryId: 'inq-albers-spatial-lisa',
    lon: -72.685,
    lat: 41.765,
    regionLabel: '50 States + D.C. · CT-2022 FIPS Guard',
    stateAbbr: 'CT',
    eraLabel: '2021–2024',
    uncertaintyRadiusMeters: 85000,
    precisionTier: 'STATE_ECOLOGICAL_PANEL',
    plainSummary:
      'Cliff–Ord Global Moran’s I, BH-FDR Anselin LISA state clusters, 2021 NIBRS coverage drops (CA 14%, FL 18%, NY 28%), and CT-2022 planning-region FIPS crosswalk.',
    connectedInquiryIds: ['inq-dual-modality-gap', 'inq-eb-small-area'],
  },
  'inq-corpus-stratification-audit': {
    inquiryId: 'inq-corpus-stratification-audit',
    lon: -94.578,
    lat: 39.099,
    regionLabel: '90-Case National Stratification Corpus',
    stateAbbr: 'MO',
    eraLabel: '1819–2026',
    uncertaintyRadiusMeters: 140000,
    precisionTier: 'CORPUS_AUDIT_FRAME',
    plainSummary:
      'Anti-headline-bias stratification audit across 90 cases measuring Shannon evenness, non-lethal harm balance, missingness regimes, and interactive HRDAG MSE.',
    connectedInquiryIds: ['inq-tulsa-1921-mse', 'inq-forecast-abstention'],
  },
  'inq-rock-springs-dispute': {
    inquiryId: 'inq-rock-springs-dispute',
    lon: -109.12,
    lat: 41.64,
    regionLabel: 'Rock Springs Wire Dispatches, WY',
    stateAbbr: 'WY',
    eraLabel: 'Sept. 1885',
    uncertaintyRadiusMeters: 24000,
    precisionTier: 'ARCHIVAL_PROVENANCE_CHAIN',
    plainSummary:
      'Competing primary casualty accounts preserved without averaging: Sept. 3 telegraph wire reprints (15 dead) collapsed to 1 chain vs. the Chinese Legation memorial (28 named).',
    connectedInquiryIds: ['inq-rock-springs-chrono', 'inq-tulsa-1921-mse'],
  },
  'inq-vincent-chin-1982': {
    inquiryId: 'inq-vincent-chin-1982',
    lon: -83.096,
    lat: 42.405,
    regionLabel: 'Highland Park / Detroit, MI',
    stateAbbr: 'MI',
    eraLabel: '1982–1987',
    uncertaintyRadiusMeters: 12000,
    precisionTier: 'MUNICIPAL_COURT_VENUE',
    plainSummary:
      'State manslaughter probation versus federal 18 U.S.C. § 245 prosecution and 1987 retrial acquittal — catalyzing national pan-Asian and cross-community civil-rights coalitions.',
    connectedInquiryIds: [
      'inq-jacky-liang-2026',
      'inq-shepard-byrd-2023',
      'inq-fourteenth-amendment',
    ],
  },
  'inq-la-massacre-1871': {
    inquiryId: 'inq-la-massacre-1871',
    lon: -118.239,
    lat: 34.056,
    regionLabel: 'Calle de los Negros / Los Angeles, CA',
    stateAbbr: 'CA',
    eraLabel: '1871–1873',
    uncertaintyRadiusMeters: 10000,
    precisionTier: 'HISTORICAL_CORRIDOR_HALO',
    plainSummary:
      'Primary coroner, press, and California Supreme Court records documenting the October 1871 massacre of Chinese residents in Los Angeles and subsequent appellate reversal.',
    connectedInquiryIds: ['inq-exclusion-1882', 'inq-rock-springs-chrono'],
  },
  'inq-exclusion-1882': {
    inquiryId: 'inq-exclusion-1882',
    lon: -122.419,
    lat: 37.775,
    regionLabel: 'San Francisco & Federal Ports, CA',
    stateAbbr: 'CA',
    eraLabel: '1882',
    uncertaintyRadiusMeters: 35000,
    precisionTier: 'FEDERAL_STATUTORY_JURISDICTION',
    plainSummary:
      'How the Chinese Exclusion Act of 1882 (22 Stat. 58) restructured federal immigration enforcement and intersected with Western local expulsions.',
    connectedInquiryIds: [
      'inq-yick-wo-1886',
      'inq-wong-kim-ark-1898',
      'inq-rock-springs-chrono',
      'inq-tacoma-seattle-1885',
    ],
  },
  'inq-tacoma-seattle-1885': {
    inquiryId: 'inq-tacoma-seattle-1885',
    lon: -122.444,
    lat: 47.253,
    regionLabel: 'Tacoma & Seattle, WA Territory',
    stateAbbr: 'WA',
    eraLabel: '1885–1886',
    uncertaintyRadiusMeters: 32000,
    precisionTier: 'TERRITORIAL_CORRIDOR',
    plainSummary:
      'Coordinated forced expulsion of Chinese residents under the “Tacoma Method” and Seattle martial-law intervention in Washington Territory.',
    connectedInquiryIds: ['inq-rock-springs-chrono', 'inq-exclusion-1882'],
  },
  'inq-yick-wo-1886': {
    inquiryId: 'inq-yick-wo-1886',
    lon: -122.408,
    lat: 37.794,
    regionLabel: 'San Francisco, CA',
    stateAbbr: 'CA',
    eraLabel: '1886',
    uncertaintyRadiusMeters: 12000,
    precisionTier: 'MUNICIPAL_ORDINANCE_SCOPE',
    plainSummary:
      'Yick Wo v. Hopkins (118 U.S. 356) established that facially neutral laws administered with discriminatory intent violate the Fourteenth Amendment.',
    connectedInquiryIds: ['inq-wong-kim-ark-1898', 'inq-fourteenth-amendment'],
  },
  'inq-wong-kim-ark-1898': {
    inquiryId: 'inq-wong-kim-ark-1898',
    lon: -122.43,
    lat: 37.805,
    regionLabel: 'Port of San Francisco, CA',
    stateAbbr: 'CA',
    eraLabel: '1898',
    uncertaintyRadiusMeters: 14000,
    precisionTier: 'FEDERAL_PORT_VENUE',
    plainSummary:
      'United States v. Wong Kim Ark (169 U.S. 649) anchored Fourteenth Amendment birthright citizenship for U.S.-born children across all communities.',
    connectedInquiryIds: ['inq-fourteenth-amendment', 'inq-exclusion-1882'],
  },
  'inq-gong-lum-1927': {
    inquiryId: 'inq-gong-lum-1927',
    lon: -90.879,
    lat: 33.794,
    regionLabel: 'Bolivar County, MS',
    stateAbbr: 'MS',
    eraLabel: '1927',
    uncertaintyRadiusMeters: 24000,
    precisionTier: 'COUNTY_SCHOOL_DISTRICT',
    plainSummary:
      'Gong Lum v. Rice (275 U.S. 78) upheld Jim Crow school exclusion of Martha Lum in Mississippi, illustrating cross-community entanglement before Brown.',
    connectedInquiryIds: [
      'inq-brown-1954',
      'inq-mendez-1947',
      'inq-rosenwald-schools',
    ],
  },
  'inq-topaz-korematsu-endo': {
    inquiryId: 'inq-topaz-korematsu-endo',
    lon: -122.27,
    lat: 37.804,
    regionLabel: 'Alameda County, CA → Millard County, UT',
    stateAbbr: 'CA',
    eraLabel: '1942–1988',
    uncertaintyRadiusMeters: 25000,
    precisionTier: 'INTER_STATE_LINEAGE',
    plainSummary:
      'Chronological reconstruction spanning Topaz incarceration, Ex parte Endo (1944), Fred Korematsu’s 1983 coram nobis vacatur, and 1988 statutory redress.',
    connectedInquiryIds: ['inq-eo9066-lineage', 'inq-fourteenth-amendment'],
  },
  'inq-elaine-1919': {
    inquiryId: 'inq-elaine-1919',
    lon: -90.854,
    lat: 34.307,
    regionLabel: 'Phillips County, AR',
    stateAbbr: 'AR',
    eraLabel: '1919–1923',
    uncertaintyRadiusMeters: 26000,
    precisionTier: 'COUNTY_OR_ADMIN_DISTRICT_POLYGON',
    plainSummary:
      'Massacre of Black sharecroppers organizing in Phillips County, Arkansas, leading to landmark federal habeas due-process review in Moore v. Dempsey (1923).',
    connectedInquiryIds: ['inq-tulsa-1921-mse', 'inq-kkk-act-1871'],
  },
  'inq-kkk-act-1871': {
    inquiryId: 'inq-kkk-act-1871',
    lon: -81.035,
    lat: 34.0,
    regionLabel: 'Reconstruction South & Congress (SC / DC)',
    stateAbbr: 'SC',
    eraLabel: '1871',
    uncertaintyRadiusMeters: 90000,
    precisionTier: 'FEDERAL_ENFORCEMENT_DISTRICT',
    plainSummary:
      'Third Enforcement Act of 1871 (17 Stat. 13 / § 1983) creating federal civil-rights enforcement remedies against organized racial terror.',
    connectedInquiryIds: ['inq-fourteenth-amendment', 'inq-shepard-byrd-2023'],
  },
  'inq-brown-1954': {
    inquiryId: 'inq-brown-1954',
    lon: -95.675,
    lat: 39.047,
    regionLabel: 'Topeka, KS & Supreme Court',
    stateAbbr: 'KS',
    eraLabel: '1954',
    uncertaintyRadiusMeters: 18000,
    precisionTier: 'MUNICIPAL_SCHOOL_DISTRICT',
    plainSummary:
      'Brown v. Board of Education (347 U.S. 483) dismantled “separate but equal” public schooling following Gong Lum and Mendez v. Westminster.',
    connectedInquiryIds: [
      'inq-mendez-1947',
      'inq-gong-lum-1927',
      'inq-fourteenth-amendment',
    ],
  },
  'inq-loving-1967': {
    inquiryId: 'inq-loving-1967',
    lon: -77.35,
    lat: 38.03,
    regionLabel: 'Caroline County, VA',
    stateAbbr: 'VA',
    eraLabel: '1967',
    uncertaintyRadiusMeters: 24000,
    precisionTier: 'COUNTY_JURISDICTION',
    plainSummary:
      'Loving v. Virginia (388 U.S. 1) invalidated racial anti-miscegenation statutes nationwide under the Fourteenth Amendment Equal Protection and Due Process Clauses.',
    connectedInquiryIds: ['inq-fourteenth-amendment', 'inq-shelley-kraemer-1948'],
  },
  'inq-freedmen-1866': {
    inquiryId: 'inq-freedmen-1866',
    lon: -95.36,
    lat: 35.75,
    regionLabel: 'Indian Territory / Eastern OK',
    stateAbbr: 'OK',
    eraLabel: '1866',
    uncertaintyRadiusMeters: 80000,
    precisionTier: 'TREATY_TERRITORIAL_POLYGON',
    plainSummary:
      '1866 Cherokee and Creek Reconstruction Treaties (14 Stat. 799) guaranteeing Freedmen citizenship rights across Indian Territory.',
    connectedInquiryIds: ['inq-tulsa-1921-mse', 'inq-boarding-schools'],
  },
  'inq-boarding-schools': {
    inquiryId: 'inq-boarding-schools',
    lon: -77.189,
    lat: 40.201,
    regionLabel: 'Carlisle, PA & 408+ Federal Sites',
    stateAbbr: 'PA',
    eraLabel: '1819–1969',
    uncertaintyRadiusMeters: 65000,
    precisionTier: 'MULTI_SITE_FEDERAL_ARCHIVE',
    plainSummary:
      'Department of the Interior investigative record documenting 408+ Federal Indian Boarding Schools with Indigenous TK/BC community stewardship protocols.',
    connectedInquiryIds: ['inq-fort-bridger-spatial', 'inq-freedmen-1866'],
  },
  'inq-guadalupe-hidalgo-1848': {
    inquiryId: 'inq-guadalupe-hidalgo-1848',
    lon: -105.938,
    lat: 35.687,
    regionLabel: 'Southwest Borderlands (NM / AZ / CA / TX)',
    stateAbbr: 'NM',
    eraLabel: '1848',
    uncertaintyRadiusMeters: 160000,
    precisionTier: 'TREATY_TERRITORIAL_POLYGON',
    plainSummary:
      '1848 Treaty of Guadalupe Hidalgo (9 Stat. 922) defining citizenship and land-grant obligations across the ceded Southwest borderlands.',
    connectedInquiryIds: ['inq-bracero-1942', 'inq-hernandez-1954'],
  },
  'inq-bracero-1942': {
    inquiryId: 'inq-bracero-1942',
    lon: -106.485,
    lat: 31.762,
    regionLabel: 'El Paso / Southwest Agricultural Corridor, TX',
    stateAbbr: 'TX',
    eraLabel: '1942–1964',
    uncertaintyRadiusMeters: 70000,
    precisionTier: 'BILATERAL_CORRIDOR',
    plainSummary:
      'Bilateral Bracero agricultural labor regime (Pub. L. 82-78), wage withholdings, and documented working conditions across Western and Southwestern farms.',
    connectedInquiryIds: ['inq-guadalupe-hidalgo-1848', 'inq-mendez-1947'],
  },
  'inq-mendez-1947': {
    inquiryId: 'inq-mendez-1947',
    lon: -117.994,
    lat: 33.751,
    regionLabel: 'Westminster / Orange County, CA',
    stateAbbr: 'CA',
    eraLabel: '1946–1947',
    uncertaintyRadiusMeters: 16000,
    precisionTier: 'COUNTY_SCHOOL_DISTRICT',
    plainSummary:
      'Mendez v. Westminster united Latino families with NAACP, AJC, and JACL amicus coalitions to strike down California school segregation before Brown.',
    connectedInquiryIds: [
      'inq-brown-1954',
      'inq-eo9066-lineage',
      'inq-hernandez-1954',
    ],
  },
  'inq-hernandez-1954': {
    inquiryId: 'inq-hernandez-1954',
    lon: -96.646,
    lat: 28.978,
    regionLabel: 'Jackson County, TX',
    stateAbbr: 'TX',
    eraLabel: '1954',
    uncertaintyRadiusMeters: 28000,
    precisionTier: 'COUNTY_COURT_VENUE',
    plainSummary:
      'Hernandez v. Texas (347 U.S. 475) held that Fourteenth Amendment jury-exclusion protection extends beyond a two-class racial binary.',
    connectedInquiryIds: ['inq-fourteenth-amendment', 'inq-mendez-1947'],
  },
  'inq-rosenwald-schools': {
    inquiryId: 'inq-rosenwald-schools',
    lon: -85.691,
    lat: 32.424,
    regionLabel: 'Tuskegee, AL & 15 Southern States',
    stateAbbr: 'AL',
    eraLabel: '1912–1932',
    uncertaintyRadiusMeters: 55000,
    precisionTier: 'REGIONAL_COALITION_NETWORK',
    plainSummary:
      'Nearly 5,000 rural schools built through matching local Black community funds, Booker T. Washington’s Tuskegee leadership, and the Julius Rosenwald Fund.',
    connectedInquiryIds: [
      'inq-hbcu-refugee-scholars',
      'inq-gong-lum-1927',
      'inq-brown-1954',
    ],
  },
  'inq-hbcu-refugee-scholars': {
    inquiryId: 'inq-hbcu-refugee-scholars',
    lon: -84.412,
    lat: 33.753,
    regionLabel: 'Atlanta, GA & Southern HBCUs',
    stateAbbr: 'GA',
    eraLabel: '1933–1955',
    uncertaintyRadiusMeters: 48000,
    precisionTier: 'INSTITUTIONAL_NETWORK',
    plainSummary:
      'Cross-community academic solidarity as Southern Historically Black Colleges and Universities sheltered Jewish scholars fleeing Nazi Germany.',
    connectedInquiryIds: ['inq-rosenwald-schools', 'inq-shelley-kraemer-1948'],
  },
  'inq-shelley-kraemer-1948': {
    inquiryId: 'inq-shelley-kraemer-1948',
    lon: -90.24,
    lat: 38.662,
    regionLabel: 'St. Louis, MO',
    stateAbbr: 'MO',
    eraLabel: '1948',
    uncertaintyRadiusMeters: 14000,
    precisionTier: 'MUNICIPAL_COVENANT_SCOPE',
    plainSummary:
      'Shelley v. Kraemer (334 U.S. 1) barred judicial enforcement of racially restrictive housing covenants across Black, Jewish, and Asian American families.',
    connectedInquiryIds: ['inq-fourteenth-amendment', 'inq-loving-1967'],
  },
  'inq-fourteenth-amendment': {
    inquiryId: 'inq-fourteenth-amendment',
    lon: -77.0047,
    lat: 38.8906,
    regionLabel: 'U.S. Capitol & Supreme Court, DC',
    stateAbbr: 'DC',
    eraLabel: '1868–1967',
    uncertaintyRadiusMeters: 18000,
    precisionTier: 'FEDERAL_CONSTITUTIONAL_HUB',
    plainSummary:
      'Constitutional nexus connecting Yick Wo, Wong Kim Ark, Mendez, Hernandez, Shelley, Brown, and Loving in one verified legal provenance graph.',
    connectedInquiryIds: [
      'inq-yick-wo-1886',
      'inq-wong-kim-ark-1898',
      'inq-brown-1954',
      'inq-shelley-kraemer-1948',
      'inq-loving-1967',
      'inq-hernandez-1954',
    ],
  },
  'inq-shepard-byrd-2023': {
    inquiryId: 'inq-shepard-byrd-2023',
    lon: -105.591,
    lat: 41.311,
    regionLabel: 'Federal 18 U.S.C. § 249 Frame (WY / US)',
    stateAbbr: 'WY',
    eraLabel: '2023 · R3',
    uncertaintyRadiusMeters: 45000,
    precisionTier: 'FEDERAL_STATUTORY_FIREWALL',
    plainSummary:
      'Quadripartite R3 legal firewall demonstrating separation of charging instruments, alleged motives, and adjudicated findings under 18 U.S.C. § 249.',
    connectedInquiryIds: ['inq-jacky-liang-2026', 'inq-vincent-chin-1982'],
  },
  'inq-eb-small-area': {
    inquiryId: 'inq-eb-small-area',
    lon: -112.5,
    lat: 39.1,
    regionLabel: 'Millard UT · Phillips AR · Sweetwater WY',
    stateAbbr: 'UT',
    eraLabel: '1990–2020',
    uncertaintyRadiusMeters: 85000,
    precisionTier: 'SMALL_AREA_COUNTY_PANEL',
    plainSummary:
      'How Clayton–Kaldor Poisson–Gamma Empirical Bayes shrinkage prevents tiny rural county denominators from dominating outlier rankings.',
    connectedInquiryIds: ['inq-albers-spatial-lisa', 'inq-rock-springs-chrono'],
  },
}

export function getInquiryGeoAnchor(inquiryId: string): InquiryGeoAnchor {
  return (
    INQUIRY_GEO_ANCHORS[inquiryId] ?? {
      inquiryId,
      lon: -96.0,
      lat: 38.5,
      regionLabel: 'United States Archive',
      stateAbbr: 'DC',
      eraLabel: '1819–2026',
      uncertaintyRadiusMeters: 80000,
      precisionTier: 'NATIONAL_SCOPE',
      plainSummary: 'Verified historical and quantitative archival inquiry.',
      connectedInquiryIds: [],
    }
  )
}

export function getInquiriesForState(stateAbbr: string): CaseInquiryItem[] {
  const upper = stateAbbr.toUpperCase()
  return CASE_INQUIRIES.filter(
    (inq) => INQUIRY_GEO_ANCHORS[inq.id]?.stateAbbr === upper,
  )
}

export const SPATIAL_LINEAGE_ARCS: ReadonlyArray<SpatialLineageArc> = [
  {
    id: 'arc-liang-chin',
    fromInquiryId: 'inq-vincent-chin-1982',
    toInquiryId: 'inq-jacky-liang-2026',
    from: [-83.096, 42.405],
    to: [-73.997, 40.635],
    relationLabel: 'Statutory & pan-Asian coalition lineage (1982 → 2026)',
    category: 'coalition',
  },
  {
    id: 'arc-exclusion-rock-springs',
    fromInquiryId: 'inq-exclusion-1882',
    toInquiryId: 'inq-rock-springs-chrono',
    from: [-122.419, 37.775],
    to: [-109.2029, 41.5875],
    relationLabel: '1882 Exclusion regime → 1885 Wyoming expulsion',
    category: 'exclusion',
  },
  {
    id: 'arc-rock-springs-tacoma',
    fromInquiryId: 'inq-rock-springs-chrono',
    toInquiryId: 'inq-tacoma-seattle-1885',
    from: [-109.2029, 41.5875],
    to: [-122.444, 47.253],
    relationLabel: '1885 Western expulsion wave (WY → WA)',
    category: 'exclusion',
  },
  {
    id: 'arc-mendez-brown',
    fromInquiryId: 'inq-mendez-1947',
    toInquiryId: 'inq-brown-1954',
    from: [-117.994, 33.751],
    to: [-95.675, 39.047],
    relationLabel: 'Multi-community amicus precedent (Mendez → Brown)',
    category: 'constitutional',
  },
  {
    id: 'arc-gong-lum-brown',
    fromInquiryId: 'inq-gong-lum-1927',
    toInquiryId: 'inq-brown-1954',
    from: [-90.879, 33.794],
    to: [-95.675, 39.047],
    relationLabel: 'Jim Crow school doctrine overturned (1927 → 1954)',
    category: 'constitutional',
  },
  {
    id: 'arc-yick-wo-14th',
    fromInquiryId: 'inq-yick-wo-1886',
    toInquiryId: 'inq-fourteenth-amendment',
    from: [-122.408, 37.794],
    to: [-77.0047, 38.8906],
    relationLabel: 'Equal Protection “evil eye” doctrine → 14th Amendment hub',
    category: 'constitutional',
  },
  {
    id: 'arc-shelley-14th',
    fromInquiryId: 'inq-shelley-kraemer-1948',
    toInquiryId: 'inq-fourteenth-amendment',
    from: [-90.24, 38.662],
    to: [-77.0047, 38.8906],
    relationLabel: 'Housing covenant coalition → 14th Amendment hub',
    category: 'coalition',
  },
  {
    id: 'arc-tulsa-elaine',
    fromInquiryId: 'inq-elaine-1919',
    toInquiryId: 'inq-tulsa-1921-mse',
    from: [-90.854, 34.307],
    to: [-95.989, 36.159],
    relationLabel: 'Multi-list HRDAG capture-recapture archive (1919 ↔ 1921)',
    category: 'quantitative',
  },
  {
    id: 'arc-rosenwald-hbcu',
    fromInquiryId: 'inq-rosenwald-schools',
    toInquiryId: 'inq-hbcu-refugee-scholars',
    from: [-85.691, 32.424],
    to: [-84.412, 33.753],
    relationLabel: 'Black–Jewish educational solidarity network (1912–1955)',
    category: 'coalition',
  },
  {
    id: 'arc-hernandez-14th',
    fromInquiryId: 'inq-hernandez-1954',
    toInquiryId: 'inq-fourteenth-amendment',
    from: [-96.646, 28.978],
    to: [-77.0047, 38.8906],
    relationLabel: 'Beyond-binary Equal Protection (Hernandez → 14th)',
    category: 'constitutional',
  },
  {
    id: 'arc-topaz-ca',
    fromInquiryId: 'inq-eo9066-lineage',
    toInquiryId: 'inq-mendez-1947',
    from: [-112.771, 39.415],
    to: [-117.994, 33.751],
    relationLabel: 'EO 9066 / JACL civil-rights solidarity (UT ↔ CA)',
    category: 'coalition',
  },
  {
    id: 'arc-dc-nibrs',
    fromInquiryId: 'inq-dual-modality-gap',
    toInquiryId: 'inq-albers-spatial-lisa',
    from: [-77.0369, 38.9072],
    to: [-72.685, 41.765],
    relationLabel: '2021 NIBRS reporting shock & CT-2022 FIPS crosswalk',
    category: 'quantitative',
  },
]
