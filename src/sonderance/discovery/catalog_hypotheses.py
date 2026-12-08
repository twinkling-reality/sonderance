"""Cross-Community Falsifiable Hypothesis Discovery & Catalog Materialization Engine.

Materializes seven deeply grounded, falsifiable `ConnectionHypothesisRecord` dossiers spanning
Sonderance's multi-community archival, statutory, judicial, and statistical catalog.

Every materialized hypothesis:
- Anchors to `>= 3` live `PUBLISHED`, non-tombstoned `Assertion` rows resolved dynamically
  from the database via canonical entity-label matching (gracefully skipping blueprints
  whose prerequisite episodes have not yet been ingested),
- Enforces `>= 4` explicit structural divergences preventing false historical equivalence,
- Specifies concrete, empirically refutable `falsification_criteria` and `required_assumptions`,
- Executes an automated live-DB `NegativeControlQuerySpec` audit via
  `validate_and_publish_connection_hypothesis(...)` and registers full Universal Lineage DAG
  edges (`SUPPORTS_HYPOTHESIS`),
- Operates idempotently by canonical title so repeated runs never create duplicate dossiers.
"""

from __future__ import annotations

import uuid
from collections.abc import Sequence
from dataclasses import dataclass

from sqlalchemy import select
from sqlalchemy.orm import Session

from sonderance.config import get_settings
from sonderance.discovery.connections import (
    ConnectionClass,
    NegativeControlQuerySpec,
    validate_and_publish_connection_hypothesis,
)
from sonderance.kernel.epistemic import PublicationState
from sonderance.kernel.models import (
    Assertion,
    ConnectionHypothesisRecord,
    Entity,
)


@dataclass(frozen=True, slots=True)
class _CrossCommunityHypothesisBlueprint:
    """Declarative blueprint for a falsifiable cross-community structural hypothesis."""

    title: str
    connection_class: ConnectionClass
    from_entity_substring: str
    to_entity_substring: str
    supporting_entity_substrings: tuple[str, ...]
    proposed_mechanism: str
    structural_divergences: tuple[str, ...]
    falsification_criteria: str
    required_assumptions: tuple[str, ...]
    negative_control_spec: NegativeControlQuerySpec
    min_supporting_assertions: int = 3


@dataclass(frozen=True, slots=True)
class CatalogHypothesisMaterializationReport:
    """Structured summary returned by `materialize_cross_community_hypotheses`."""

    total_blueprints: int
    created_count: int
    reused_count: int
    skipped_missing_grounding_count: int
    created_arks: tuple[str, ...] = ()
    reused_arks: tuple[str, ...] = ()
    skipped_titles: tuple[str, ...] = ()
    hypotheses: tuple[ConnectionHypothesisRecord, ...] = ()


CROSS_COMMUNITY_HYPOTHESIS_BLUEPRINTS: tuple[_CrossCommunityHypothesisBlueprint, ...] = (
    # -----------------------------------------------------------------------
    # 1. Municipal Occupational, Licensing & Alien-Land Exclusion Arc (1879-1952)
    # -----------------------------------------------------------------------
    _CrossCommunityHypothesisBlueprint(
        title="Municipal Occupational, Licensing & Alien-Land Exclusion Arc (1879-1952)",
        connection_class=ConnectionClass.INSTITUTIONAL_OR_LEGAL_LINEAGE,
        from_entity_substring="Ho Ah Kow v. Nunan",
        to_entity_substring="Sei Fujii v. State",
        supporting_entity_substrings=(
            "Ho Ah Kow v. Nunan",
            "Yick Wo v. Hopkins",
            "Terrace v. Thompson",
            "Oyama v. California",
            "Takahashi v. Fish and Game Commission",
            "Shelley v. Kraemer",
            "Sei Fujii v. State",
        ),
        proposed_mechanism=(
            "Municipal and state regulatory regimes across Pacific Coast and metropolitan "
            "jurisdictions repeatedly repurposed facially neutral police-power ordinances, "
            "occupational licensing bars, federal naturalization-ineligibility hooks, and "
            "judicially enforced real-property covenants to restrict Asian, Black, and "
            "minority economic livelihoods and land tenure. Federal and state appellate "
            "courts dismantled these interlocking barriers sequentially: beginning with "
            "equal-protection invalidation of pretextual municipal ordinances (Ho Ah Kow 1879; "
            "Yick Wo 1886), retrenching during the 1923 Alien Land Law era (Terrace v. Thompson), "
            "and culminating in post-WWII constitutional convergence across Oyama (1948), "
            "Takahashi (1948), Shelley v. Kraemer (1948), and Sei Fujii (1952)."
        ),
        structural_divergences=(
            (
                "Regulatory instrument divergence: Ho Ah Kow (1879) and Yick Wo (1886) challenged "
                "facially neutral San Francisco municipal jail and wooden-laundry ordinances "
                "applied discriminatorily by local officials, whereas Terrace (1923), Oyama (1948), "
                "Takahashi (1948), and Sei Fujii (1952) challenged explicit state statutes enacted "
                "by legislatures or ballot initiatives."
            ),
            (
                "Public statutory escheat vs. private restrictive covenants: California and "
                "Washington Alien Land Laws operated via state attorney-general statutory escheat "
                "and commercial fishing-license denials keyed to federal naturalization bars, "
                "whereas Shelley v. Kraemer (1948) invalidated state-court equitable injunctions "
                "enforcing private residential subdivision deed covenants."
            ),
            (
                "Citizenship and federal-preemption posture: Yick Wo, Terrace, Takahashi, and "
                "Sei Fujii directly implicated non-citizen resident 'persons' and federal "
                "supremacy over immigration and commercial treaties, whereas Oyama protected a "
                "native-born U.S. citizen child's property transfer and Shelley protected U.S. "
                "citizen homebuyers facing racial deed restrictions."
            ),
            (
                "Economic geography and property domain: San Francisco custodial/laundry ordinances "
                "and Southern California coastal commercial fishing bans targeted urban service "
                "and maritime livelihoods, Alien Land Laws targeted irrigated rural agricultural "
                "leases and freeholds, and Shelley targeted metropolitan residential housing markets."
            ),
            (
                "Doctrinal trajectory non-linearity: Terrace v. Thompson (1923) explicitly upheld "
                "alien-land classifications for 25 years despite Yick Wo (1886), demonstrating "
                "judicial retrenchment rather than monotonic expansion of Fourteenth Amendment "
                "scrutiny until 1948-1952."
            ),
        ),
        falsification_criteria=(
            "Falsified if published appellate opinions and party/amicus briefs in Oyama (1948), "
            "Takahashi (1948), Shelley (1948), and Sei Fujii (1952) exhibit zero doctrinal "
            "engagement with Yick Wo / Terrace equal-protection and state-action precedents or "
            "demonstrate that Alien Land Law invalidation rested exclusively on non-constitutional "
            "statutory repeal rather than Fourteenth Amendment scrutiny."
        ),
        required_assumptions=(
            "Published federal and California appellate opinions accurately document the doctrinal "
            "authorities invoked to uphold or invalidate municipal ordinances, licensing bars, "
            "alien land statutes, and judicial covenant enforcement.",
            "Comparing state-statute escheat cases alongside private-covenant enforcement cases "
            "tracks overlapping Fourteenth Amendment state-action and classification doctrines "
            "without collapsing their distinct private-law vs. statutory mechanisms.",
        ),
        negative_control_spec=NegativeControlQuerySpec(
            comparable_entity_type="COURT_CASE",
            temporal_window_edtf="1850/1960",
        ),
    ),
    # -----------------------------------------------------------------------
    # 2. Testimony Disqualification, Jury Exclusion & Federal Civil-Rights Jurisdiction Arc (1854-1992)
    # -----------------------------------------------------------------------
    _CrossCommunityHypothesisBlueprint(
        title="Testimony Disqualification, Jury Exclusion & Federal Civil-Rights Jurisdiction Arc (1854-1992)",
        connection_class=ConnectionClass.INSTITUTIONAL_OR_LEGAL_LINEAGE,
        from_entity_substring="People v. Hall",
        to_entity_substring="United States v. Piche",
        supporting_entity_substrings=(
            "People v. Hall",
            "Hernandez v. Texas",
            "United States v. Price",
            "United States v. Ebens",
            "Shaare Tefila Congregation v. Cobb",
            "Saint Francis College v. Al-Khazraji",
            "United States v. Lane",
            "United States v. Piche",
        ),
        proposed_mechanism=(
            "Procedural exclusion from state courtrooms — beginning with statutory bars on "
            "non-white witness testimony (People v. Hall 1854) and systematic county jury-venire "
            "exclusion of Mexican Americans (Hernandez v. Texas 1954) — created structural "
            "impunity for anti-minority violence that drove incremental expansion of federal "
            "civil-rights jurisdiction. Reconstruction-era conspiracy and civil-remedy statutes "
            "(18 U.S.C. §§ 241-242 in United States v. Price 1966; 42 U.S.C. §§ 1981-1982 in "
            "Al-Khazraji and Shaare Tefila 1987) and the 1968 federally-protected-activities "
            "statute (18 U.S.C. § 245(b)(2) tested in United States v. Ebens 1986 and affirmed "
            "in United States v. Lane 1989 and United States v. Piche 1992) established federal "
            "forums across Black, Chinese/Asian American, Mexican American, Jewish, and Arab "
            "American communities."
        ),
        structural_divergences=(
            (
                "State procedural exclusion vs. federal statutory prosecution: People v. Hall (1854) "
                "and Hernandez v. Texas (1954) adjudicated state-court evidentiary disqualification "
                "and county grand/petit jury-selection exclusions, whereas Price (1966), Ebens "
                "(1986), Lane (1989), and Piche (1992) adjudicated federal criminal prosecutions "
                "and Shaare Tefila / Al-Khazraji (1987) adjudicated private federal civil remedies."
            ),
            (
                "State-action requirement vs. private-actor reach: Section 242 in Price required "
                "willful action under color of state law (or private conspiracy with state officers "
                "under Section 241), whereas 18 U.S.C. § 245(b)(2) in Ebens, Lane, and Piche and "
                "42 U.S.C. §§ 1981-1982 in Al-Khazraji and Shaare Tefila reached purely private "
                "defendants subject to specific statutory activity or contractual/property hooks."
            ),
            (
                "Statutory class-coverage architecture: Hernandez broke the Fourteenth Amendment "
                "'two-class' binary for Mexican-American jurors, Al-Khazraji and Shaare Tefila "
                "construed 1866 Civil Rights Act 'racial' ancestry protections to cover Arab and "
                "Jewish plaintiffs based on 19th-century usage, and Section 245 enumerated race, "
                "color, religion, and national origin coupled to federally protected activities."
            ),
            (
                "Divergent adjudication outcomes under federal review: United States v. Ebens "
                "(1986) resulted in Sixth Circuit reversal on evidentiary/witness-preparation grounds "
                "and subsequent retrial acquittal, contrasting sharply with sustained federal "
                "convictions in Lane (1989) and Piche (1992) and reinstated indictments in Price."
            ),
            (
                "Burden of proof and remedy structure: Criminal prosecutions under Sections 241, "
                "242, and 245 required proof beyond a reasonable doubt of specific willful intent "
                "tied to protected rights or activities, whereas civil suits under Sections 1981 "
                "and 1982 proceeded under preponderance standards for private damages and injunctions."
            ),
        ),
        falsification_criteria=(
            "Falsified if congressional legislative history of the 1866 Civil Rights Act, the "
            "1870-1871 Enforcement Acts, and Title I of the Civil Rights Act of 1968 (18 U.S.C. "
            "§ 245), together with appellate dockets in Price, Ebens, Al-Khazraji, Shaare Tefila, "
            "Lane, and Piche, show that federal civil-rights jurisdiction operated independently "
            "of state-court immunity, jury exclusion, or non-prosecution failures."
        ),
        required_assumptions=(
            "Appellate opinions and statutory histories accurately record both the underlying "
            "state-level prosecutorial/procedural posture and the federal jurisdictional hooks.",
            "Grouping criminal civil-rights prosecutions with civil Section 1981/1982 ancestry "
            "rulings illuminates shared federal statutory-coverage architecture without equating "
            "their distinct evidentiary burdens or remedies.",
        ),
        negative_control_spec=NegativeControlQuerySpec(
            comparable_entity_type="COURT_CASE",
            temporal_window_edtf="1850/1995",
        ),
    ),
    # -----------------------------------------------------------------------
    # 3. Local-to-Federal Multiracial School Desegregation & Language-Access Litigation Arc (1885-1974)
    # -----------------------------------------------------------------------
    _CrossCommunityHypothesisBlueprint(
        title="Local-to-Federal Multiracial School Desegregation & Language-Access Litigation Arc (1885-1974)",
        connection_class=ConnectionClass.INSTITUTIONAL_OR_LEGAL_LINEAGE,
        from_entity_substring="Tape v. Hurley",
        to_entity_substring="Lau v. Nichols",
        supporting_entity_substrings=(
            "Tape v. Hurley",
            "Gong Lum v. Rice",
            "Lemon Grove School District",
            "Mendez v. Westminster",
            "Brown v. Board of Education",
            "Cisneros v. Corpus Christi",
            "Lau v. Nichols",
        ),
        proposed_mechanism=(
            "Public-school exclusion litigation moved iteratively across Chinese American, "
            "Mexican American, and Black communities from local state-court statutory writs "
            "(Tape v. Hurley 1885; Alvarez v. Lemon Grove 1931) and Jim Crow constitutional "
            "defeat (Gong Lum v. Rice 1927), through federal Ninth Circuit ultra-vires "
            "desegregation with cross-community amici (Mendez v. Westminster 1947) and federal "
            "Fourteenth Amendment abolition of de jure segregation (Brown v. Board of Education "
            "1954), to explicit extension of Brown's identifiable-minority protection to Mexican "
            "American students (Cisneros v. Corpus Christi ISD 1970) and federal Title VI "
            "meaningful-language-access remedies for Chinese-speaking pupils (Lau v. Nichols 1974)."
        ),
        structural_divergences=(
            (
                "State statutory writ vs. federal constitutional vs. federal Title VI basis: "
                "Tape (1885), Alvarez (1931), and Mendez (1947) prevailed primarily because local "
                "school boards exceeded existing California statutory authority, Brown (1954) and "
                "Cisneros (1970) rested on the federal Fourteenth Amendment Equal Protection Clause, "
                "and Lau (1974) rested strictly on Title VI of the Civil Rights Act of 1964 and "
                "HEW regulations without reaching the Fourteenth Amendment."
            ),
            (
                "Legislative circumvention backlash vs. binding federal supremacy: Immediately "
                "after Tape v. Hurley (1885), the California legislature amended the school code "
                "to authorize separate 'Oriental' schools, whereas post-Brown federal decrees and "
                "Title VI funding conditions foreclosed state statutory re-segregation."
            ),
            (
                "De jure state-constitutional mandate vs. local administrative districting: "
                "Mississippi in Gong Lum (1927) and Southern/border states in Brown (1954) enforced "
                "explicit state statutory or constitutional racial mandates, whereas Lemon Grove "
                "(1931), Orange County in Mendez (1947), and Corpus Christi in Cisneros (1970) "
                "segregated Mexican-American pupils via local board boundary manipulation and "
                "ostensible language-proficiency rationales."
            ),
            (
                "Physical racial integration vs. affirmative linguistic accommodation: Desegregation "
                "cases from Tape through Cisneros sought elimination of racially separated schools "
                "and classrooms, whereas Lau v. Nichols (1974) challenged facially identical "
                "English-only instruction in integrated classrooms as denying meaningful educational "
                "access to non-English-speaking Chinese American students."
            ),
            (
                "Judicial hierarchy and geographic precedential reach: Alvarez v. Lemon Grove (1931) "
                "was an unappealed San Diego Superior Court writ binding one district and Cisneros "
                "(1970) was a federal district court decree in South Texas, whereas Gong Lum, "
                "Brown, and Lau set binding nationwide U.S. Supreme Court precedent."
            ),
        ),
        falsification_criteria=(
            "Falsified if published opinions, amicus briefs, and HEW/DOJ enforcement records in "
            "Mendez (1947), Brown (1954), Cisneros (1970), and Lau (1974) show zero doctrinal "
            "citation or institutional continuity linking earlier California and Mississippi "
            "school-exclusion litigation to post-1954 multiracial desegregation and Title VI "
            "language-access doctrine."
        ),
        required_assumptions=(
            "Published trial and appellate rulings accurately reflect the statutory, constitutional, "
            "and administrative rationales litigated by parents, civil-rights organizations, and "
            "school districts across 1885-1974.",
            "Treating desegregation and Title VI language-access litigation as an interconnected "
            "educational-equity arc preserves the sharp doctrinal boundary between Equal "
            "Protection intent standards and statutory disparate-impact enforcement.",
        ),
        negative_control_spec=NegativeControlQuerySpec(
            comparable_entity_type="COURT_CASE",
            temporal_window_edtf="1880/1976",
        ),
    ),
    # -----------------------------------------------------------------------
    # 4. Executive Emergency Incarceration, Suppressed Intelligence & Coram Nobis Redress Arc (1942-2022)
    # -----------------------------------------------------------------------
    _CrossCommunityHypothesisBlueprint(
        title="Executive Emergency Incarceration, Suppressed Intelligence & Coram Nobis Redress Arc (1942-2022)",
        connection_class=ConnectionClass.INSTITUTIONAL_OR_LEGAL_LINEAGE,
        from_entity_substring="Executive Order 9066",
        to_entity_substring="Proclamation 10341",
        supporting_entity_substrings=(
            "Executive Order 9066",
            "Korematsu v. United States, 584 F. Supp. 1406",
            "Hirabayashi v. United States, 828 F.2d 591",
            "Civil Liberties Act of 1988",
            "Proclamation 10341",
        ),
        proposed_mechanism=(
            "Executive Order 9066 (1942) authorized military exclusion and mass incarceration "
            "of Japanese Americans without individual hearings while wartime federal briefs "
            "withheld Naval Intelligence (Ringle), FBI, and FCC assessments contradicting claims "
            "of military necessity and concealed alterations to General DeWitt's Final Report. "
            "Four decades later, declassified archival discovery enabled coordinated federal "
            "writs of error coram nobis vacating the criminal convictions in Korematsu (N.D. Cal. "
            "1984) and Hirabayashi (9th Cir. 1987), directly reinforcing the evidentiary record "
            "behind the Civil Liberties Act of 1988 and formal executive repudiation of wartime "
            "bureaucratic euphemisms in Day of Remembrance Proclamation 10341 (2022)."
        ),
        structural_divergences=(
            (
                "Institutional branch and legal force divergence: Executive Order 9066 (1942) was "
                "an operative wartime executive decree backed by criminal enforcement (Pub. L. "
                "77-503), Korematsu (1984) and Hirabayashi (1987) were adversarial Article III "
                "coram nobis adjudications, the Civil Liberties Act of 1988 was a bicameral "
                "statutory appropriations measure, and Proclamation 10341 (2022) was a non-binding "
                "commemorative presidential proclamation."
            ),
            (
                "Individual conviction vacatur vs. collective statutory redress: Coram nobis orders "
                "vacated individual felony/misdemeanor records of Fred Korematsu and Gordon "
                "Hirabayashi without formally overruling the 1944 Supreme Court legal precedent "
                "at the time, whereas the Civil Liberties Act of 1988 granted formal congressional "
                "apologies and $20,000 redress payments to over 82,000 surviving incarcerees."
            ),
            (
                "Curfew vs. exclusion evidentiary scope across coram nobis courts: Judge Patel in "
                "Korematsu (1984) vacated the exclusion conviction on unopposed government motion "
                "and documented DOJ suppression of ONI/FBI/FCC intelligence, whereas the Ninth "
                "Circuit in Hirabayashi (1987) reversed a partial district-court split to vacate "
                "BOTH the exclusion and curfew convictions after finding DeWitt's altered Final "
                "Report fatally tainted military-necessity claims."
            ),
            (
                "Contemporaneous judicial deference vs. archival forensic reconstruction: Wartime "
                "courts deferred to unverified executive representations of military exigency in "
                "1943-1944, whereas the 1980s coram nobis and CWRIC proceedings depended on newly "
                "located National Archives and FOIA records exposing internal DOJ objections "
                "(Ennis/Burling) suppressed during original briefing."
            ),
        ),
        falsification_criteria=(
            "Falsified if the N.D. Cal. (584 F. Supp. 1406) and Ninth Circuit (828 F.2d 591) "
            "coram nobis findings, the CWRIC Personal Justice Denied report, and 1988 House/Senate "
            "floor records show that the suppressed wartime intelligence memoranda and altered "
            "DeWitt draft report played no evidentiary role in vacating the convictions or "
            "enacting the Civil Liberties Act of 1988."
        ),
        required_assumptions=(
            "Declassified DOJ, War Department, and National Archives documents cited in the "
            "1984 and 1987 coram nobis opinions accurately establish what wartime executive "
            "officials knew at the time Supreme Court briefs were filed.",
            "Tracing institutional continuity across executive orders, judicial vacaturs, "
            "congressional redress, and executive proclamations preserves their distinct legal "
            "bindingness and remedial scopes.",
        ),
        negative_control_spec=NegativeControlQuerySpec(
            comparable_entity_type="COURT_CASE",
            temporal_window_edtf="1940/2025",
        ),
    ),
    # -----------------------------------------------------------------------
    # 5. Indigenous Treaty Sovereignty, Forced Assimilation & Repatriation Regulatory Arc (1866-2024)
    # -----------------------------------------------------------------------
    _CrossCommunityHypothesisBlueprint(
        title="Indigenous Treaty Sovereignty, Forced Assimilation & Repatriation Regulatory Arc (1866-2024)",
        connection_class=ConnectionClass.SHARED_CAUSAL_MECHANISM_HYPOTHESIS,
        from_entity_substring="1866 Cherokee & Creek Freedmen Treaty",
        to_entity_substring="Native American Graves Protection and Repatriation Act Final Rule",
        supporting_entity_substrings=(
            "1866 Cherokee & Creek Freedmen Treaty",
            "United States v. Sioux Nation of Indians",
            "Morton v. Mancari",
            "Indian Child Welfare Act of 1978",
            "BIA Indian Child Welfare Act Proceedings Final Rule",
            "Federal Indian Boarding School System",
            "Proclamation 10870",
            "Native American Graves Protection and Repatriation Act Final Rule",
        ),
        proposed_mechanism=(
            "Federal Indian law reflects a recurring structural tension between unilateral "
            "federal treaty abrogation and forced cultural/familial assimilation (Dawes-era "
            "roll separations following the 1866 Freedmen treaties, the 1877 Black Hills taking "
            "adjudicated in Sioux Nation 1980, and the 1819-1969 Federal Indian Boarding School "
            "System spanning 417 institutions memorialized in 2024 Proclamation 10870) and the "
            "countervailing recognition of tribal nations as sovereign political polities "
            "(Morton v. Mancari 1974), which underpins enforceable federal statutory and "
            "regulatory remedies protecting tribal family jurisdiction (ICWA 1978 & 2016 BIA "
            "Final Rule) and ancestral repatriation duty of care (2023 DOI NAGPRA Final Rule)."
        ),
        structural_divergences=(
            (
                "Political-sovereignty trust doctrine vs. racial-classification jurisprudence: "
                "Morton v. Mancari (1974) anchored federal tribal classifications to quasi-sovereign "
                "political status and treaty obligations rather than suspect racial categories, "
                "fundamentally distinguishing federal Indian law from standard Fourteenth Amendment "
                "anti-discrimination doctrine."
            ),
            (
                "Monetary just-compensation taking vs. territorial/cultural restitution: United "
                "States v. Sioux Nation (1980) awarded Fifth Amendment monetary compensation for "
                "the 1877 Black Hills abrogation without restoring land title (an award the Lakota "
                "nations declined), whereas ICWA (1978/2016) restored ongoing tribal court family "
                "jurisdiction and the 2023 NAGPRA Final Rule mandated physical repatriation and "
                "free, prior, and informed consent for human remains and funerary objects."
            ),
            (
                "Tribal internal citizenship boundaries vs. federal-state-museum duties: The 1866 "
                "Cherokee/Creek Freedmen treaties and subsequent Dawes Commission roll separations "
                "structured intra-tribal citizenship and cross-community Black-Indigenous treaty "
                "obligations, whereas the 2016 BIA ICWA Rule binds state child-custody courts and "
                "the 2023 DOI NAGPRA Rule binds federally funded museums and federal agencies."
            ),
            (
                "Historic forced-assimilation apparatus vs. modern commemorative & regulatory "
                "accountability: The Federal Indian Boarding School System operated across 150 "
                "years under federal Civilization Fund statutes and religious contracting, whereas "
                "the 2022-2024 DOI Investigative Reports and Proclamation 10870 (Carlisle National "
                "Monument) create federal archival accounting and heritage protection without "
                "establishing direct individual monetary compensation."
            ),
            (
                "Binding APA rulemaking vs. treaty and statutory instruments: Treaty ratifications "
                "(1866/1868) and statutes (ICWA 1978) establish primary federal authority, whereas "
                "25 CFR Part 23 (2016) and 43 CFR Part 10 (2023) operationalize enforcement through "
                "Administrative Procedure Act notice-and-comment rulemaking subject to agency "
                "revision and administrative-law review."
            ),
        ),
        falsification_criteria=(
            "Falsified if congressional ICWA findings (25 U.S.C. § 1901), DOI Federal Indian "
            "Boarding School investigative volumes, and Federal Register preambles to 81 FR "
            "38778 (2016) and 88 FR 86452 (2023) demonstrate that federal child-welfare and "
            "repatriation regulations were adopted independently of historic treaty-sovereignty "
            "doctrine and federal boarding-school/assimilation removal policies."
        ),
        required_assumptions=(
            "Federal Register regulatory preambles, Supreme Court treaty opinions, and DOI "
            "investigative findings accurately reflect the causal policy linkages cited by "
            "Congress and the Department of the Interior.",
            "Synthesizing treaty abrogation, Freedmen citizenship, boarding-school assimilation, "
            "ICWA, and NAGPRA preserves tribal-nation specificity and does not treat distinct "
            "Indigenous nations or Black-Indigenous histories as monolithic.",
        ),
        negative_control_spec=NegativeControlQuerySpec(
            comparable_entity_type="STATUTE",
            temporal_window_edtf="1860/2025",
        ),
    ),
    # -----------------------------------------------------------------------
    # 6. Federal Demographic Taxonomy Breaks & Dual-Modality Bias Measurement Divergence Arc (1997-2026)
    # -----------------------------------------------------------------------
    _CrossCommunityHypothesisBlueprint(
        title="Federal Demographic Taxonomy Breaks & Dual-Modality Bias Measurement Divergence Arc (1997-2026)",
        connection_class=ConnectionClass.SHARED_CAUSAL_MECHANISM_HYPOTHESIS,
        from_entity_substring="OMB 1997 Revisions to Federal Race and Ethnicity Data Standards",
        to_entity_substring="2026 Killing of Jie Cai 'Jacky' Liang",
        supporting_entity_substrings=(
            "OMB 1997 Revisions to Federal Race and Ethnicity Data Standards",
            "OMB 2024 Statistical Policy Directive No. 15",
            "U.S. Census Bureau 2020 DHC Disclosure Avoidance Tribal Consultation",
            "FBI CJIS Hate Crime Incident Report Information Collection",
            "FBI CJIS 2026 National Incident-Based Reporting System (NIBRS)",
            "2012 Oak Creek Sikh Temple",
            "2021-2023 Hate-Crime Killing of Yao Pan Ma",
            "2021-2026 Killing of Vicha Ratanapakdee",
            "2026 Killing of Jie Cai 'Jacky' Liang",
        ),
        proposed_mechanism=(
            "Quantitative rates of bias-motivated violence are jointly shaped by two "
            "institutional measurement mechanisms rather than raw incidence alone: (a) federal "
            "denominator taxonomy and privacy-noise breaks — from OMB's 1997 Asian/NHPI split "
            "and multiracial reporting (62 FR 58782) through 2020 Census TopDown Differential "
            "Privacy DAS tribal consultations (87 FR 50833) to OMB's 2024 combined "
            "race-ethnicity format and MENA minimum category (89 FR 22182) — and (b) voluntary "
            "police-reporting, bias-category expansion, and prosecutorial charging funnels "
            "(2015 UCR anti-Sikh disaggregation after Oak Creek, 2021/2026 FBI CJIS Hate Crime "
            "and NIBRS transitions under 86 FR 7417 and 91 FR 7525) that cause statutory "
            "hate-crime adjudications (Yao Pan Ma) to diverge systematically from uncharged, "
            "base-offense, or split-court contemporary R3 homicides (Vicha Ratanapakdee; "
            "Jie Cai 'Jacky' Liang 2026)."
        ),
        structural_divergences=(
            (
                "Population denominator regime vs. incident numerator regime: OMB 1997/2024 SPD-15 "
                "revisions and 2020 Census DAS govern demographic population denominators (who is "
                "counted in Asian, NHPI, AIAN, Hispanic, or MENA strata), whereas FBI CJIS/NIBRS "
                "and municipal police ledgers govern administrative incident numerators subject "
                "to voluntary agency participation and missing-not-at-random (MNAR) underreporting."
            ),
            (
                "Statutory bias-charge conviction vs. uncharged/non-bias prosecution: Contemporary "
                "fatal cases sharing salient community-documented vulnerability diverge sharply "
                "at prosecutorial screening — Yao Pan Ma resulted in a statutory hate-crime "
                "manslaughter conviction counted in administrative hate-crime tallies, whereas "
                "Vicha Ratanapakdee yielded an involuntary-manslaughter conviction without a "
                "hate-crime charge and Jie Cai 'Jacky' Liang (2026) proceeded in split Youth "
                "Part / Family Court without a current bias enhancement."
            ),
            (
                "Taxonomy-visibility lag vs. retrospective disaggregation: Sikh, Arab/MENA, and "
                "NHPI communities experienced multi-decade statistical invisibility prior to "
                "targeted administrative breaks (1997 Asian/NHPI split, 2015 FBI UCR anti-Sikh "
                "addition following 2012 Oak Creek, 2024 OMB MENA minimum category), preventing "
                "naive unbridged longitudinal rate comparisons across taxonomy vintages."
            ),
            (
                "Small-area privacy noise vs. municipal scope regimes: 2020 Census TopDown DAS "
                "injects bounded statistical noise disproportionately affecting small tribal and "
                "rural subgroup denominators, whereas urban administrative series diverge primarily "
                "because local police portals adopt incompatible statutory vs. non-criminal "
                "bias-incident definitions and NIBRS submission cutoffs."
            ),
            (
                "Closed adjudicated archival record vs. active R3 contemporary posture: Historical "
                "Federal Register standards and closed convictions (2012 Oak Creek; Yao Pan Ma) "
                "carry settled public legal determinations, whereas 2026 proceedings (Jie Cai "
                "'Jacky' Liang) remain R3 contemporary active tracks governed by strict "
                "presumption-of-innocence and pending-adjudication separation."
            ),
        ),
        falsification_criteria=(
            "Falsified if longitudinal audits comparing FBI UCR/NIBRS administrative hate-crime "
            "series against BJS NCVS victimization surveys, pre/post-2015 anti-Sikh counts, "
            "and contemporary municipal charging dockets show constant reporting ratios across "
            "jurisdictions, zero denominator discontinuity at 1997/2020/2024 OMB-Census breaks, "
            "and complete alignment between community-reported fatal assaults and statutory "
            "hate-crime indictments."
        ),
        required_assumptions=(
            "Federal Register notices (62 FR 58782, 86 FR 7417, 87 FR 50833, 89 FR 22182, "
            "91 FR 7525) accurately specify federal statistical collection boundaries and "
            "taxonomy transition dates.",
            "Analyzing prosecutorial charging divergence across closed and active R3 cases "
            "documents institutional measurement funnels without asserting uncharged legal "
            "guilt or substituting administrative counts for victimization incidence.",
        ),
        negative_control_spec=NegativeControlQuerySpec(
            comparable_entity_type="HISTORICAL_EVENT",
            temporal_window_edtf="1995/2026",
        ),
    ),
    # -----------------------------------------------------------------------
    # 7. Statutory Hate-Crime Charging Divergence, Multi-Track Juvenile/Competency Routing & Historical Sentencing Gaps (1982-2026)
    # -----------------------------------------------------------------------
    _CrossCommunityHypothesisBlueprint(
        title=(
            "Statutory Hate-Crime Charging Divergence, Multi-Track Juvenile/Competency "
            "Routing & Historical Sentencing Gaps (1982-2026)"
        ),
        connection_class=ConnectionClass.INSTITUTIONAL_OR_LEGAL_LINEAGE,
        from_entity_substring="United States v. Ebens",
        to_entity_substring="Jacky' Liang",
        supporting_entity_substrings=(
            "United States v. Ebens",
            "Balbir Singh Sodhi",
            "Atlanta-Area Spa Shootings",
            "Yao Pan Ma",
            "GuiYing Ma",
            "Michelle Alyssa Go",
            "Christina Yuna Lee",
            "Vicha Ratanapakdee",
            "Buffalo Tops",
            "Tree of Life",
            "New York Penal Law § 485.05",
            "Jacky' Liang",
        ),
        proposed_mechanism=(
            "Across four decades from the 1982 killing of Vincent Chin and United States v. Ebens "
            "(1986) through the November-December 2026 Brooklyn subway killing of Jie Cai 'Jacky' "
            "Liang, statutory hate-crime charging outcomes and sentencing trajectories are governed "
            "by interlocking legal-institutional bottlenecks rather than victim-community impact "
            "alone: (a) narrow statutory proof-of-selection elements under federal (18 U.S.C. "
            "§§ 245, 247, 249) and state (NY Penal Law §§ 485.05, 490.28; O.C.G.A. § 17-10-17) "
            "regimes, which sustain bias convictions when direct slurs, sworn allocutions, or "
            "ideological manifestos exist (Yao Pan Ma, Tree of Life, Buffalo Tops) while routing "
            "factually salient killings without admissible selection proof into base-offense "
            "prosecutions (Balbir Singh Sodhi pre-Shepard-Byrd, GuiYing Ma, Christina Yuna Lee, "
            "Vicha Ratanapakdee, Cherokee County's Atlanta spa plea); and (b) statutory forum "
            "bifurcation across dual federal/state dockets, county-line jurisdictional splits "
            "(Cherokee vs. Fulton County), adult forensic psychiatric competency tracks (NY CPL "
            "Article 730 in Michelle Alyssa Go), and age-differentiated Raise the Age Youth Part "
            "versus confidential Family Court juvenile delinquency tracks (NY CPL Article 722 and "
            "Family Court Act Article 3 in Jie Cai 'Jacky' Liang)."
        ),
        structural_divergences=(
            (
                "Statutory era and federal jurisdictional availability (1982-2026): United States v. "
                "Ebens (1982-1987) turned on 18 U.S.C. § 245(b)(2)'s federally-protected-activity "
                "requirement and Balbir Singh Sodhi (2001) predated the 2009 Matthew Shepard and "
                "James Byrd Jr. Hate Crimes Prevention Act (18 U.S.C. § 249), whereas Tree of Life "
                "(2018-2023) and Buffalo Tops (2022-2023) proceeded under post-2009 federal "
                "§§ 247/249 statutes and New York's 2020 Penal Law § 490.28 hate-motivated "
                "domestic terrorism law."
            ),
            (
                "Admissible proof-of-selection threshold vs. uncharged base-offense convictions: "
                "Yao Pan Ma (sworn NY Penal Law § 485.05 guilty-plea admission), Tree of Life "
                "(explicit online antisemitic declarations), and Buffalo Tops (explicit racist "
                "manifesto and ZIP-code selection) met statutory selection proof beyond a "
                "reasonable doubt, whereas GuiYing Ma (20-year base manslaughter plea), Christina "
                "Yuna Lee (30-to-life murder and sexually motivated burglary plea), Vicha "
                "Ratanapakdee (jury acquittal on murder and elder abuse; involuntary manslaughter "
                "conviction without bias charge), and Jacky Liang (no Penal Law § 485.05 charge "
                "at December 7, 2026 indictment stage) diverged at prosecutorial screening."
            ),
            (
                "Adult criminal dockets vs. psychiatric competency and Raise the Age juvenile "
                "tracks: Adult defendants in Ebens, Sodhi, Yao Pan Ma, GuiYing Ma, Christina Yuna "
                "Lee, Vicha Ratanapakdee, Tree of Life, and Buffalo Tops faced standard adult "
                "criminal forums, whereas Michelle Alyssa Go's prosecution entered two years of "
                "sealed NY CPL Article 730 inpatient psychiatric unfitness commitment and Jacky "
                "Liang's 2026 case bifurcated across NY CPL Article 722 Supreme Court Youth Part "
                "(17-year-old respondent) and confidential Family Court Act Article 3 delinquency "
                "proceedings (12- and 15-year-old respondents with strict statutory minor redaction)."
            ),
            (
                "Multi-county and dual-sovereignty forum splits vs. single-county charging: The "
                "2021-2026 Atlanta-area spa shootings bifurcated across adjacent Georgia counties, "
                "yielding a closed July 2021 non-bias malice-murder plea in Cherokee County "
                "alongside Fulton County's contested pending O.C.G.A. § 17-10-17 race, national-"
                "origin, and gender hate-crime notice, while Tree of Life and Buffalo Tops "
                "mobilized federal civil-rights jurisdiction alongside or beyond state courts."
            ),
            (
                "Premeditated ideological mass shootings vs. interpersonal transit and street "
                "homicides: Tree of Life (11 murdered in a house of worship), Buffalo Tops (10 "
                "murdered in a targeted supermarket), and the Atlanta-area spas (8 killed across "
                "three workplaces) left extensive pre-attack digital or geographic planning trails, "
                "whereas Vincent Chin, Yao Pan Ma, GuiYing Ma, Michelle Alyssa Go, Christina Yuna "
                "Lee, Vicha Ratanapakdee, and Jacky Liang involved single-victim street, apartment, "
                "or subway homicides where spontaneous escalation or unrecorded speech constrains "
                "evidentiary proof."
            ),
            (
                "Closed adjudicated judgments vs. active R3 proceedings under presumption of "
                "innocence: Ebens, Sodhi, Yao Pan Ma, GuiYing Ma, Christina Yuna Lee, Vicha "
                "Ratanapakdee, Tree of Life, and Buffalo Tops carry settled verdicts or sentences, "
                "whereas Fulton County's Atlanta-spa trial, Michelle Alyssa Go's post-restoration "
                "pretrial docket, and Jacky Liang's December 2026 Youth Part and Family Court "
                "proceedings remain active R3 tracks strictly governed by presumption of innocence, "
                "quadripartite fact/charge/motive/finding firewalls, and minor confidentiality."
            ),
        ),
        falsification_criteria=(
            "Falsified if comparative docket audits across state and federal homicide prosecutions "
            "(1982-2026) show that statutory hate-crime charging rates, judicial sentencing "
            "distributions, and forum routing remain invariant across (a) availability of explicit "
            "verbal or documentary proof of protected-class selection, (b) federal vs. state "
            "statutory jurisdiction, and (c) adult criminal vs. CPL Art. 730 competency vs. Raise "
            "the Age / Family Court juvenile tracks."
        ),
        required_assumptions=(
            "Published appellate opinions, DOJ civil-rights releases, district attorney filings, "
            "OCME determinations, and consolidated New York statutes accurately document the "
            "charging instruments, forum-routing rules, and dispositions across 1982-2026.",
            "Comparing charging and sentencing divergence across closed judgments and active R3 "
            "cases examines institutional legal funnels without asserting uncharged guilt, "
            "equating adult and juvenile legal culpability, or disclosing minor respondent PII.",
        ),
        negative_control_spec=NegativeControlQuerySpec(
            comparable_entity_type="HISTORICAL_EVENT",
            temporal_window_edtf="1980/2026",
        ),
    ),
)


def _find_entity_by_label_substring(
    entities: Sequence[Entity],
    label_substring: str,
) -> Entity | None:
    """Deterministically resolve the first non-tombstoned entity matching `label_substring`."""
    needle = label_substring.strip().casefold()
    if not needle:
        return None
    matches = [
        ent
        for ent in entities
        if ent.tombstoned_at is None and needle in ent.canonical_label.casefold()
    ]
    if not matches:
        return None
    # Prefer exact case-insensitive match first, then shortest canonical label, then lexical/UUID
    matches.sort(
        key=lambda e: (
            0 if e.canonical_label.casefold() == needle else 1,
            len(e.canonical_label),
            e.canonical_label.casefold(),
            str(e.id),
        )
    )
    return matches[0]


def _resolve_published_assertions_for_entity(
    session: Session,
    entity_id: uuid.UUID,
) -> list[Assertion]:
    """Return deterministically ordered PUBLISHED, non-tombstoned assertions for an entity."""
    subject_rows = list(
        session.scalars(
            select(Assertion)
            .where(
                Assertion.subject_entity_id == entity_id,
                Assertion.publication_state == PublicationState.PUBLISHED.value,
                Assertion.tombstoned_at.is_(None),
            )
            .order_by(Assertion.predicate.asc(), Assertion.id.asc())
        ).all()
    )
    if subject_rows:
        return subject_rows
    return list(
        session.scalars(
            select(Assertion)
            .where(
                Assertion.object_entity_id == entity_id,
                Assertion.publication_state == PublicationState.PUBLISHED.value,
                Assertion.tombstoned_at.is_(None),
            )
            .order_by(Assertion.predicate.asc(), Assertion.id.asc())
        ).all()
    )


def materialize_cross_community_hypotheses(
    session: Session,
    *,
    naan: str | None = None,
    shoulder: str | None = None,
) -> CatalogHypothesisMaterializationReport:
    """Idempotently validate and materialize cross-community falsifiable hypotheses against the live DB.

    Resolves canonical entities and their `PUBLISHED` `Assertion` IDs dynamically from `session`.
    Any blueprint whose endpoint entities or minimum supporting assertions are not yet present in
    the database is gracefully skipped (so partial catalogs never raise errors). Existing
    hypotheses with matching titles are reused verbatim without creating duplicates.
    """
    settings = get_settings()
    eff_naan = naan if naan is not None else settings.ark_naan
    eff_shoulder = shoulder if shoulder is not None else settings.ark_shoulder

    all_entities = list(
        session.scalars(
            select(Entity)
            .where(Entity.tombstoned_at.is_(None))
            .order_by(Entity.canonical_label.asc(), Entity.id.asc())
        ).all()
    )

    created_arks: list[str] = []
    reused_arks: list[str] = []
    skipped_titles: list[str] = []
    materialized: list[ConnectionHypothesisRecord] = []

    for bp in CROSS_COMMUNITY_HYPOTHESIS_BLUEPRINTS:
        existing = session.scalar(
            select(ConnectionHypothesisRecord).where(
                ConnectionHypothesisRecord.title == bp.title
            )
        )
        if existing is not None:
            reused_arks.append(existing.ark_id)
            materialized.append(existing)
            continue

        from_ent = _find_entity_by_label_substring(all_entities, bp.from_entity_substring)
        to_ent = _find_entity_by_label_substring(all_entities, bp.to_entity_substring)
        if from_ent is None or to_ent is None or from_ent.id == to_ent.id:
            skipped_titles.append(bp.title)
            continue

        supporting_ids: list[uuid.UUID] = []
        seen_assertion_ids: set[uuid.UUID] = set()
        for ent_sub in bp.supporting_entity_substrings:
            matched_ent = _find_entity_by_label_substring(all_entities, ent_sub)
            if matched_ent is None:
                continue
            ent_assertions = _resolve_published_assertions_for_entity(session, matched_ent.id)
            if not ent_assertions:
                continue
            primary_asrt = ent_assertions[0]
            if primary_asrt.id not in seen_assertion_ids:
                seen_assertion_ids.add(primary_asrt.id)
                supporting_ids.append(primary_asrt.id)

        if len(supporting_ids) < max(3, bp.min_supporting_assertions):
            skipped_titles.append(bp.title)
            continue

        record = validate_and_publish_connection_hypothesis(
            session,
            connection_class=bp.connection_class,
            from_entity_id=from_ent.id,
            to_entity_id=to_ent.id,
            title=bp.title,
            proposed_mechanism=bp.proposed_mechanism,
            supporting_assertion_ids=supporting_ids,
            structural_divergences=bp.structural_divergences,
            falsification_criteria=bp.falsification_criteria,
            required_assumptions=bp.required_assumptions,
            negative_control_query=bp.negative_control_spec,
            naan=eff_naan,
            shoulder=eff_shoulder,
        )
        created_arks.append(record.ark_id)
        materialized.append(record)

    return CatalogHypothesisMaterializationReport(
        total_blueprints=len(CROSS_COMMUNITY_HYPOTHESIS_BLUEPRINTS),
        created_count=len(created_arks),
        reused_count=len(reused_arks),
        skipped_missing_grounding_count=len(skipped_titles),
        created_arks=tuple(created_arks),
        reused_arks=tuple(reused_arks),
        skipped_titles=tuple(skipped_titles),
        hypotheses=tuple(materialized),
    )
