import { execFileSync } from 'node:child_process'
import fs from 'node:fs'
import os from 'node:os'
import path from 'node:path'
import { fileURLToPath, pathToFileURL } from 'node:url'
import AxeBuilder from '@axe-core/playwright'
import { expect, test } from '@playwright/test'

const __filename = fileURLToPath(import.meta.url)
const __dirname = path.dirname(__filename)
const repoRoot = path.resolve(__dirname, '../..')

test.describe('Sonderance Full-Stack & Offline Archival Edition E2E Verification', () => {
  test('0. 3-stage spatial journey: Orientation, Interactive Globe <-> Flat Atlas, Archival Guide, / Ask veil, S/W Custody & Limits, and WCAG 2.1 AA in Light & Obsidian', async ({
    page,
  }) => {
    const consoleErrors: string[] = []
    const externalRequests: string[] = []
    page.on('console', (msg) => {
      if (msg.type() === 'error') consoleErrors.push(msg.text())
    })
    page.on('pageerror', (err) => consoleErrors.push(err.message))
    page.on('request', (req) => {
      const url = req.url()
      if (/^https?:\/\//i.test(url) && !/^https?:\/\/(127\.0\.0\.1|localhost)/i.test(url)) {
        externalRequests.push(url)
      }
    })

    const assertZeroWcag = async (label: string) => {
      const results = await new AxeBuilder({ page })
        .withTags(['wcag2a', 'wcag2aa'])
        .analyze()
      const actionable = results.violations.filter((v) =>
        ['critical', 'serious', 'moderate'].includes(v.impact ?? ''),
      )
      expect(
        actionable,
        `WCAG 2.1 AA violations in ${label}: ${JSON.stringify(actionable, null, 2)}`,
      ).toEqual([])
    }

    // Stage 1: Orientation Landing (Daylight Paper + Obsidian WCAG 2.1 AA)
    await page.goto('/')
    await expect(page.getByTestId('orientation-stage')).toBeVisible()
    const stage1Guide = page.getByTestId('sentinel-canvas')
    await expect(stage1Guide).toBeVisible()
    await expect(stage1Guide).toHaveAttribute('data-sentinel-mode', 'human')
    await assertZeroWcag('Stage 1 Orientation (Light)')

    // Step editorial beats & verify living Archival Guide morphs smoothly with zero DOM remount
    await stage1Guide.evaluate((el) => {
      ;(el as HTMLElement & { __guideId?: string }).__guideId = 'orient-guide-01'
    })
    const beatTabs = page.getByTestId('orientation-stage').getByRole('tab')
    await expect(beatTabs).toHaveCount(3)
    await beatTabs.nth(1).click()
    await expect(stage1Guide).toHaveAttribute('data-sentinel-mode', 'sphere')
    expect(
      await stage1Guide.evaluate(
        (el) => (el as HTMLElement & { __guideId?: string }).__guideId === 'orient-guide-01',
      ),
    ).toBe(true)

    // Toggle Obsidian Dark on Stage 1 and verify WCAG 2.1 AA
    await page.keyboard.press('t')
    await expect(page.locator('html')).toHaveAttribute('data-theme', 'dark')
    await assertZeroWcag('Stage 1 Orientation (Dark)')
    await page.keyboard.press('t')
    await expect(page.locator('html')).toHaveAttribute('data-theme', 'light')

    // Open frosted Principles sheet & close with Escape
    await page.getByRole('button', { name: 'Principles' }).click()
    await expect(page.getByTestId('orientation-info-sheet')).toBeVisible()
    await assertZeroWcag('Stage 1 Frosted Principles Sheet (Light)')
    await page.keyboard.press('Escape')
    await expect(page.getByTestId('orientation-info-sheet')).toHaveCount(0)

    // Stage 2: Enter Interactive 3D Globe <-> Flat Equal-Area Spatial Atlas
    await page.getByTestId('opening-start-btn').click()
    const atlas = page.getByTestId('spatial-atlas-explorer')
    await expect(atlas).toBeVisible()
    await expect(atlas).toHaveAttribute('data-atlas-projection', 'globe')
    await expect(page.getByTestId('atlas-treaties-layer').locator('[data-treaty-id]')).toHaveCount(3)
    await expect(page.getByTestId('atlas-focal-card')).toBeVisible()
    await assertZeroWcag('Stage 2 Spatial Atlas Globe 3D (Light)')

    // Switch to Flat Equal-Area via [M] shortcut and check all 51 states + lenses
    await page.keyboard.press('m')
    await expect(atlas).toHaveAttribute('data-atlas-projection', 'flat')
    await expect(page.getByTestId('atlas-states-layer').locator('[data-state-abbr]')).toHaveCount(51)
    await page.getByTestId('atlas-lens-nibrs_coverage').click()
    await assertZeroWcag('Stage 2 Spatial Atlas Flat NIBRS Lens (Light)')

    await page.keyboard.press('t')
    await expect(page.locator('html')).toHaveAttribute('data-theme', 'dark')
    await assertZeroWcag('Stage 2 Spatial Atlas Flat (Dark)')
    await page.keyboard.press('t')
    await page.getByTestId('atlas-lens-archive').click()

    // Test "/" Ask veil & live /api/v1/search + "S"/"W" Custody & Limits frosted overlay
    await page.keyboard.press('/')
    const askOverlay = page.getByTestId('ask-veil-overlay')
    await expect(askOverlay).toBeVisible()
    await page.getByTestId('ask-veil-input').fill('Rosenwald')
    await expect(askOverlay).toContainText(/Rosenwald/i)
    await assertZeroWcag('Ask Veil Overlay (Light)')
    await page.keyboard.press('Escape')
    await expect(page.getByTestId('ask-veil-overlay')).toHaveCount(0)

    await page.keyboard.press('s')
    const custodyOverlay = page.getByTestId('custody-limits-overlay')
    await expect(custodyOverlay).toBeVisible()
    await assertZeroWcag('Custody & ARK Overlay (Light)')
    await page.keyboard.press('w')
    await expect(custodyOverlay).toContainText(/Ring-0 guardrails/i)
    await assertZeroWcag('Epistemic Limits & R2/R3 Gate Overlay (Light)')
    await page.keyboard.press('Escape')
    await expect(page.getByTestId('custody-limits-overlay')).toHaveCount(0)

    // Launch into Stage 3 Reading Stage from Atlas Focal Card
    await page.getByTestId('atlas-open-dossier-btn').click()
    await expect(page.getByTestId('staleness-banner')).toBeVisible()
    await expect(page.getByTestId('sentinel-canvas')).toBeVisible()

    expect(externalRequests).toEqual([])
    expect(consoleErrors).toEqual([])
  })

  test('1. one-click primary-source traceability, L0-L3 monotonic disclosure, forecast abstention, and live lineage staleness', async ({
    page,
  }) => {
    await page.goto('/?view=inquiry')

    await expect(page.getByTestId('staleness-banner')).toBeVisible()
    await expect(page.locator('.narrative-segment').first()).toBeVisible()

    // Opt in to R2/R3 primary archival witness viewing for full custody & IIIF inspection
    const traumaToggle = page.getByTestId('trauma-gate-toggle')
    if ((await traumaToggle.getAttribute('aria-pressed')) !== 'true') {
      await traumaToggle.click()
      await expect(traumaToggle).toHaveAttribute('aria-pressed', 'true')
    }

    // Click an inline narrative citation badge -> opens Primary-Source Split-Screen Evidence Drawer
    const firstNarrativeBadge = page
      .locator('.narrative-segment')
      .first()
      .getByTestId('citation-badge')
      .first()
    await firstNarrativeBadge.click()

    const drawer = page.getByTestId('evidence-drawer')
    await expect(drawer).toBeVisible()

    // Verify SourceArtifact custody metadata (CAS SHA-256 digest & holding institution)
    await expect(drawer).toContainText('CAS SHA-256 Digest:')
    await expect(drawer).toContainText('Holding Institution:')
    await expect(drawer.locator('code').first()).toHaveText(/^[0-9a-f]{16}/i)

    // Verify verbatim EvidenceSpan exact_quote
    const exactQuote = drawer.getByTestId('evidence-exact-quote')
    await expect(exactQuote).toBeVisible()
    const quoteText = (await exactQuote.textContent())?.trim() ?? ''
    expect(quoteText.length).toBeGreaterThan(15)

    // Verify IIIF 3.0 scan region viewer with xywh crop coordinates
    const iiifViewer = drawer.getByTestId('iiif-region-viewer')
    await expect(iiifViewer).toBeVisible()
    await expect(iiifViewer).toContainText(/xywh=\d+,\d+,\d+,\d+/)
    await expect(iiifViewer.locator('svg[role="img"]')).toBeVisible()

    // Verify 5D epistemic state vector decomposition
    const epistemicVector = drawer.getByTestId('epistemic-5d-vector')
    await expect(epistemicVector).toBeVisible()
    await expect(epistemicVector).toContainText('1. Comprehension Mode')
    await expect(epistemicVector).toContainText('2. Polarity')
    await expect(epistemicVector).toContainText('3. Evidentiary Status')
    await expect(epistemicVector).toContainText('5. Corroboration & Calibration')

    // Verify copyable BibTeX / CSL-JSON / ARK cryptographic citation receipt
    const receipt = drawer.getByTestId('citation-receipt')
    await expect(receipt).toBeVisible()
    await expect(receipt.locator('pre')).toContainText('@')

    await receipt.getByRole('tab', { name: 'CSL-JSON' }).click()
    await expect(receipt.locator('pre')).toContainText('"id"')

    await receipt.getByRole('tab', { name: 'ARK Receipt' }).click()
    await expect(receipt.locator('pre')).toContainText('"source_content_sha256"')

    await drawer.locator('#close-evidence-drawer-btn').click()
    await expect(page.getByTestId('evidence-drawer')).toHaveCount(0)

    // Switch progressive disclosure monotonically from L0 (summary) through L3 (raw_evidence)
    const switcher = page.getByTestId('disclosure-depth-switcher')
    await expect(switcher).toBeVisible()

    await switcher.locator('#disclosure-tab-summary').click()
    await expect(switcher.locator('#disclosure-tab-summary')).toHaveAttribute(
      'aria-selected',
      'true',
    )
    await expect(page.getByTestId('raw-evidence-witnesses-panel')).toHaveCount(0)
    const l0Count = await page.locator('.narrative-segment').count()
    expect(l0Count).toBeGreaterThanOrEqual(1)

    await switcher.locator('#disclosure-tab-contextual').click()
    await expect(switcher.locator('#disclosure-tab-contextual')).toHaveAttribute(
      'aria-selected',
      'true',
    )
    const l1Count = await page.locator('.narrative-segment').count()
    expect(l1Count).toBeGreaterThanOrEqual(l0Count)

    await switcher.locator('#disclosure-tab-scholarly').click()
    await expect(switcher.locator('#disclosure-tab-scholarly')).toHaveAttribute(
      'aria-selected',
      'true',
    )
    const l2Count = await page.locator('.narrative-segment').count()
    expect(l2Count).toBeGreaterThanOrEqual(l1Count)

    await switcher.locator('#disclosure-tab-raw_evidence').click()
    await expect(switcher.locator('#disclosure-tab-raw_evidence')).toHaveAttribute(
      'aria-selected',
      'true',
    )
    const l3Count = await page.locator('.narrative-segment').count()
    expect(l3Count).toBeGreaterThanOrEqual(l2Count)

    const rawWitnessPanel = page.getByTestId('raw-evidence-witnesses-panel')
    await expect(rawWitnessPanel).toBeVisible()
    expect(await rawWitnessPanel.locator('article').count()).toBeGreaterThanOrEqual(1)

    // Verify EpistemicAbstentionCard on unanchored police-incident forecast abstention query
    await page.locator('#exemplar-forecast_or_abstention-btn').click()
    const abstentionCard = page.getByTestId('epistemic-abstention-card')
    await expect(abstentionCard).toBeVisible()
    await expect(abstentionCard).toContainText('5-Stage ForecastEligibilityGate Refusal')
    await expect(page.getByTestId('manski-bounds-chart').first()).toHaveAttribute(
      'data-forbid-central-line',
      'true',
    )

    // Verify live StalenessBanner (STALE_DEPENDENCY) after triggering upstream assertion revision
    await page.locator('#exemplar-relational-btn').click()
    const stalenessBanner = page.getByTestId('staleness-banner')
    await expect(stalenessBanner).toContainText('Lineage DAG: FRESH')

    await stalenessBanner.locator('#simulate-upstream-revision-btn').click()
    await expect(stalenessBanner).toContainText('Lineage DAG: STALE_DEPENDENCY')
    await expect(stalenessBanner).toContainText('Stale Upstream Dependency Warning:')
    await expect(stalenessBanner.locator('#recompile-fresh-plan-btn')).toBeVisible()
  })

  test('2. strict Manski partial-identification grammar, gamma slider, quantile dotplot, EB shrinkage, and PELT 2021 NIBRS break', async ({
    page,
  }) => {
    await page.goto('/?view=inquiry')
    await page.getByTestId('nav-dynamics').click()

    const manskiSvg = page.getByTestId('manski-bounds-chart').first()
    await expect(manskiSvg).toBeVisible()
    await expect(manskiSvg).toHaveAttribute('data-forbid-central-line', 'true')

    // Inspect rendered SVG DOM inside [data-testid="manski-bounds-chart"]:
    // Upper & lower bracket rects/groups MUST exist; ZERO central <path>, <polyline>, <line>, or <circle> elements may exist!
    const bracketGroupCount = await manskiSvg.locator('g[role="group"]').count()
    expect(bracketGroupCount).toBeGreaterThanOrEqual(3)
    expect(await manskiSvg.locator('g[role="group"] rect').count()).toBeGreaterThanOrEqual(
      bracketGroupCount * 3,
    )
    await expect(manskiSvg.locator('path')).toHaveCount(0)
    await expect(manskiSvg.locator('polyline')).toHaveCount(0)
    await expect(manskiSvg.locator('line')).toHaveCount(0)
    await expect(manskiSvg.locator('circle')).toHaveCount(0)

    // Interact with [data-testid="manski-gamma-slider"] and verify dynamic sensitivity response
    const gammaSlider = page.getByTestId('manski-gamma-slider').first()
    await expect(gammaSlider).toBeVisible()
    const manskiFigure = page.locator('figure').filter({ has: manskiSvg }).first()
    const initialControlsText = (await manskiFigure.locator('.chart-controls-bar').textContent()) ?? ''

    const maxAttr = Number((await gammaSlider.getAttribute('max')) ?? '1')
    expect(maxAttr).toBeGreaterThan(0)
    await gammaSlider.fill(String(maxAttr))
    await expect(manskiFigure.locator('.chart-controls-bar')).not.toHaveText(initialControlsText)

    // Confirm zero central line elements remain after slider update
    await expect(manskiSvg.locator('path')).toHaveCount(0)
    await expect(manskiSvg.locator('polyline')).toHaveCount(0)
    await expect(manskiSvg.locator('line')).toHaveCount(0)
    await expect(manskiSvg.locator('circle')).toHaveCount(0)

    // Verify Kay (2016) discrete frequency quantile dotplot
    const dotplotSvg = page.getByTestId('quantile-dotplot')
    await expect(dotplotSvg).toBeVisible()
    const dots20Count = await dotplotSvg.locator('circle').count()
    expect(dots20Count).toBeGreaterThanOrEqual(20)

    await page.getByRole('button', { name: '50 Dots (2% each)' }).click()
    const dots50Count = await dotplotSvg.locator('circle').count()
    expect(dots50Count).toBeGreaterThan(dots20Count)

    // Verify Clayton-Kaldor Empirical Bayes small-area shrinkage chart
    const ebChart = page.getByTestId('eb-shrinkage-chart')
    await expect(ebChart).toBeVisible()

    // Verify PELT 4-Gate structural break marker & 2021 SRS-to-NIBRS MEASUREMENT_COVERAGE_BREAK attribution
    const peltMarkers = page.getByTestId('pelt-break-marker')
    await expect(peltMarkers.first()).toBeVisible()
    const peltFigure = page.locator('figure').filter({ has: page.getByTestId('pelt-break-chart') })
    await expect(peltFigure).toContainText('MEASUREMENT_COVERAGE_BREAK')
    await expect(peltFigure).toContainText('2021')
  })

  test('3. R2 trauma content gate, quadripartite legal-scope banners, subgraph & connection divergences, and collective intelligence quorum/Merkle proof', async ({
    page,
  }) => {
    await page.goto('/?view=inquiry')

    // Confirm trauma gate starts unacknowledged (false)
    const traumaToggle = page.getByTestId('trauma-gate-toggle')
    await expect(traumaToggle).toHaveAttribute('aria-pressed', 'false')

    // Navigate to Chronicle & Subgraph and click an R2 trauma-gated historical record
    await page.getByTestId('nav-explorer').click()
    await expect(page.getByTestId('provenance-subgraph-svg')).toBeVisible()

    const r2AssertionCard = page
      .locator('article')
      .filter({ hasText: /R2/ })
      .filter({ has: page.getByTestId('citation-badge') })
      .first()
    await expect(r2AssertionCard).toBeVisible()
    await r2AssertionCard.getByTestId('citation-badge').first().click()

    // Verify trauma content gate interstitial blocks raw verbatim quote display
    const drawer = page.getByTestId('evidence-drawer')
    await expect(drawer).toBeVisible()
    const gateCard = drawer.getByTestId('trauma-content-gate')
    await expect(gateCard).toBeVisible()
    await expect(drawer.getByTestId('evidence-exact-quote')).toHaveCount(0)

    // Click opt-in acknowledgment button -> verbatim primary witness loads cleanly
    await gateCard.locator('#acknowledge-trauma-gate-btn').click()
    await expect(drawer.getByTestId('trauma-content-gate')).toHaveCount(0)
    await expect(drawer.getByTestId('evidence-exact-quote')).toBeVisible()
    const loadedQuote = (await drawer.getByTestId('evidence-exact-quote').textContent())?.trim() ?? ''
    expect(loadedQuote.length).toBeGreaterThan(15)

    await drawer.locator('#close-evidence-drawer-btn').click()
    await expect(page.getByTestId('evidence-drawer')).toHaveCount(0)

    // Verify multi-hop Provenance Subgraph rendering & hop switching
    const subgraphSvg = page.getByTestId('provenance-subgraph-svg')
    expect(await subgraphSvg.locator('circle').count()).toBeGreaterThanOrEqual(2)
    await page.locator('#subgraph-hop-3-btn').click()
    await expect(subgraphSvg).toBeVisible()

    // Verify competing historical interpretations side-by-side & ConnectionHypothesis (>= 3 divergences)
    await expect(
      page.getByRole('heading', {
        name: /Competing Historical Accounts/i,
      }),
    ).toBeVisible()

    const divergencesBlock = page.getByTestId('connection-divergences').first()
    await expect(divergencesBlock).toBeVisible()
    const divergenceItems = await divergencesBlock.locator('li').count()
    expect(divergenceItems).toBeGreaterThanOrEqual(3)

    // Navigate to Stewardship & Quorum (Section IV)
    await page.getByTestId('nav-community').click()

    // Verify LegalScopeBanner separates documented event, charges, alleged motives, and adjudicated findings
    const legalBanners = page.getByTestId('legal-scope-banner')
    await expect(legalBanners.first()).toBeVisible()
    await expect(legalBanners.first()).toContainText('1. Documented Event Summary')
    await expect(legalBanners.first()).toContainText('2. Official Charging Instruments')
    await expect(legalBanners.first()).toContainText('3. Attributed Alleged Motives')
    await expect(legalBanners.first()).toContainText('4. Adjudicated Legal Findings')
    await expect(page.locator('#main-monograph-content')).toContainText('NO_BILL_RETURNED')

    // Submit a structured contribution and verify self-review is blocked (SELF_REVIEW_FORBIDDEN)
    await page.locator('#contributor-id-input').fill('e2e_archival_contributor')
    await page.locator('#submit-contribution-btn').click()

    const govBanner = page.getByTestId('governance-error-banner')
    await expect(govBanner).toBeVisible()
    await expect(govBanner).toContainText('CONTRIBUTION_RECORDED')

    await page.locator('#test-self-review-block-btn').click()
    await expect(page.locator('#reviewer-id-input')).toHaveValue('e2e_archival_contributor')
    await page.locator('#submit-independent-review-btn').click()
    await expect(govBanner).toContainText('SELF_REVIEW_FORBIDDEN')

    // Verify live Salted RFC 6962 Merkle PublicationSnapshot cryptographic verification
    const verifySnapBtn = page.getByTestId('verify-merkle-snapshot-btn').first()
    await expect(verifySnapBtn).toBeVisible()
    await verifySnapBtn.click()

    const merkleProof = page.getByTestId('merkle-verification-proof').first()
    await expect(merkleProof).toBeVisible()
    await expect(merkleProof).toContainText('RFC 6962 Salted Merkle Proof Verified (100% Match)')
  })

  test('4. WCAG 2.1 AA axe-core accessibility audit and keyboard navigation', async ({ page }) => {
    await page.goto('/?view=inquiry')
    await expect(page.getByTestId('staleness-banner')).toBeVisible()

    const assertZeroWcagViolations = async (viewLabel: string) => {
      const results = await new AxeBuilder({ page })
        .withTags(['wcag2a', 'wcag2aa'])
        .analyze()
      const actionableViolations = results.violations.filter((v) =>
        ['critical', 'serious', 'moderate'].includes(v.impact ?? ''),
      )
      expect(
        actionableViolations,
        `WCAG 2.1 AA violations in ${viewLabel}: ${JSON.stringify(actionableViolations, null, 2)}`,
      ).toEqual([])
    }

    // 1. Understanding Reader view
    await assertZeroWcagViolations('Understanding Reader')

    // 2. Keyboard navigation: Tab focus progression, Enter to open Evidence Drawer, Escape to close
    await page.keyboard.press('Tab')
    const firstFocusedTag = await page.evaluate(() => document.activeElement?.tagName ?? '')
    expect(['BUTTON', 'A', 'INPUT', 'SELECT']).toContain(firstFocusedTag)

    // Opt in trauma gate via keyboard Enter so primary witness drawer opens cleanly
    const traumaToggle = page.getByTestId('trauma-gate-toggle')
    await traumaToggle.focus()
    await page.keyboard.press('Enter')
    await expect(traumaToggle).toHaveAttribute('aria-pressed', 'true')

    const citationBadge = page
      .locator('.narrative-segment')
      .first()
      .getByTestId('citation-badge')
      .first()
    await citationBadge.focus()
    await page.keyboard.press('Enter')
    await expect(page.getByTestId('evidence-drawer')).toBeVisible()

    // Audit open Evidence Drawer for WCAG 2.1 AA compliance
    await assertZeroWcagViolations('Open Primary-Source Evidence Drawer')

    // Press Escape to close Evidence Drawer
    await page.keyboard.press('Escape')
    await expect(page.getByTestId('evidence-drawer')).toHaveCount(0)

    // 3. Quantitative Grammar view
    await page.getByTestId('nav-dynamics').click()
    await expect(page.getByTestId('manski-bounds-chart').first()).toBeVisible()
    await assertZeroWcagViolations('Quantitative Grammar')

    // 4. Chronicle & Subgraph view
    await page.getByTestId('nav-explorer').click()
    await expect(page.getByTestId('provenance-subgraph-svg')).toBeVisible()
    await assertZeroWcagViolations('Chronicle & Subgraph')

    // 5. Stewardship & Quorum view (Light mode)
    await page.getByTestId('nav-community').click()
    await expect(page.getByTestId('legal-scope-banner').first()).toBeVisible()
    await assertZeroWcagViolations('Stewardship & Quorum (Light)')

    // 6. Toggle Deep Obsidian Dark Mode via [T] button and re-audit WCAG 2.1 AA across all views
    const themeToggle = page.getByTestId('theme-toggle')
    await themeToggle.click()
    await expect(page.locator('html')).toHaveAttribute('data-theme', 'dark')
    await assertZeroWcagViolations('Stewardship & Quorum (Dark)')

    await page.getByTestId('nav-understanding').click()
    await expect(page.getByTestId('sentinel-canvas')).toBeVisible()
    await assertZeroWcagViolations('Understanding Reader (Dark)')

    await page.getByTestId('nav-dynamics').click()
    await expect(page.getByTestId('manski-bounds-chart').first()).toBeVisible()
    await assertZeroWcagViolations('Quantitative Grammar (Dark)')

    await page.getByTestId('nav-explorer').click()
    await expect(page.getByTestId('provenance-subgraph-svg')).toBeVisible()
    await assertZeroWcagViolations('Chronicle & Subgraph (Dark)')
  })

  test('6. v19 Jacky Liang R3 firewall, zero-remount SentinelCanvas, 8-facet multi-community catalog, and all 5 research-grade visual instruments', async ({
    page,
  }) => {
    const consoleErrors: string[] = []
    const externalRequests: string[] = []
    page.on('console', (msg) => {
      if (msg.type() === 'error') {
        consoleErrors.push(msg.text())
      }
    })
    page.on('pageerror', (err) => {
      consoleErrors.push(err.message)
    })
    page.on('request', (req) => {
      const url = req.url()
      if (/^https?:\/\//i.test(url) && !/^https?:\/\/(127\.0\.0\.1|localhost)/i.test(url)) {
        externalRequests.push(url)
      }
    })

    await page.goto('/?view=inquiry')
    await expect(page.getByTestId('staleness-banner')).toBeVisible()

    // 1. Verify SentinelCanvas zero DOM remount on question hover (human <-> sphere)
    const canvas = page.getByTestId('sentinel-canvas')
    await expect(canvas).toBeVisible()
    await expect(canvas).toHaveAttribute('data-sentinel-mode', 'human')
    await canvas.evaluate((el) => {
      ;(el as HTMLElement & { __sentinelIdentity?: string }).__sentinelIdentity =
        'stable-node-01'
    })

    await page.getByTestId('question-honest-did').hover()
    await expect(canvas).toHaveAttribute('data-sentinel-mode', 'sphere')
    const sameNodeAfterSphere = await canvas.evaluate(
      (el) =>
        (el as HTMLElement & { __sentinelIdentity?: string }).__sentinelIdentity ===
        'stable-node-01',
    )
    expect(sameNodeAfterSphere).toBe(true)

    await page.getByTestId('question-jacky-liang-2026').hover()
    await expect(canvas).toHaveAttribute('data-sentinel-mode', 'human')
    const sameNodeAfterHuman = await canvas.evaluate(
      (el) =>
        (el as HTMLElement & { __sentinelIdentity?: string }).__sentinelIdentity ===
        'stable-node-01',
    )
    expect(sameNodeAfterHuman).toBe(true)

    // 2. Verify 8-facet progressive case selector covers all 32+ backend entities
    const facetRail = page.getByTestId('inquiry-facet-rail')
    await expect(facetRail.getByRole('button')).toHaveCount(8)
    await page.getByTestId('toggle-all-inquiries-btn').click()
    expect(await page.locator('.case-question-row').count()).toBeGreaterThanOrEqual(30)

    // 3. Click Jacky Jie Cai Liang (2026) R3 inquiry -> verify live QuadripartiteR3FirewallCard + Provenance DAG (<= 2 visuals!)
    await page.getByTestId('question-jacky-liang-2026').click()
    const r3Card = page.getByTestId('quadripartite-r3-firewall')
    await expect(r3Card).toBeVisible()
    await expect(page.getByTestId('p06-redaction-badge')).toContainText('True')
    await expect(r3Card).toContainText('Maimonides Medical Center')
    await expect(r3Card).toContainText('10.00')
    await expect(r3Card).toContainText('CHARGED_PENDING_TRIAL')
    await expect(r3Card).toContainText('King Center')
    await expect(r3Card).toContainText('485.05')
    await expect(page.getByTestId('provenance-lineage-dag')).toBeVisible()

    // Progressive visual discipline: strictly <= 2 visual instruments visible on inquiry stage
    expect(await page.locator('#main-monograph-content figure.chart-figure').count()).toBeLessThanOrEqual(2)

    // Audit Jacky Liang view in Light & Dark modes
    const lightLiangAxe = await new AxeBuilder({ page })
      .withTags(['wcag2a', 'wcag2aa'])
      .analyze()
    expect(
      lightLiangAxe.violations.filter((v) =>
        ['critical', 'serious', 'moderate'].includes(v.impact ?? ''),
      ),
    ).toEqual([])

    await page.keyboard.press('t')
    await expect(page.locator('html')).toHaveAttribute('data-theme', 'dark')
    const darkLiangAxe = await new AxeBuilder({ page })
      .withTags(['wcag2a', 'wcag2aa'])
      .analyze()
    expect(
      darkLiangAxe.violations.filter((v) =>
        ['critical', 'serious', 'moderate'].includes(v.impact ?? ''),
      ),
    ).toEqual([])
    await page.keyboard.press('t')
    await expect(page.locator('html')).toHaveAttribute('data-theme', 'light')

    // 4. Verify live HonestDiD Breakdown Fan (forbid_central_point_line: true) paired with CausalEventStudyChart
    await page.getByTestId('question-honest-did').click()
    const honestSvg = page.getByTestId('honest-did-chart')
    await expect(honestSvg).toBeVisible()
    await expect(honestSvg).toHaveAttribute('data-forbid-central-line', 'true')
    await expect(honestSvg.locator('path')).toHaveCount(0)
    await expect(honestSvg.locator('polyline')).toHaveCount(0)
    await expect(honestSvg.locator('line')).toHaveCount(0)
    await expect(honestSvg.locator('circle')).toHaveCount(0)

    // 5. Verify live Dual-Modality Reporting Gap (~30x) & Census Racial-Taxonomy Breaks + dataset-first synthesis prose
    await page.getByTestId('question-dual-modality-gap').click()
    await expect(page.getByTestId('dual-modality-reporting-chart')).toBeVisible()
    await expect(page.getByTestId('census-taxonomy-breaks-strip')).toContainText('1870')
    await expect(page.getByTestId('census-taxonomy-breaks-strip')).toContainText('2000')
    await expect(page.locator('.narrative-ledger')).toContainText(/NCVS|NIBRS|coverage/i)
    await expect(page.locator('.narrative-ledger')).not.toContainText(/Rock Springs/i)
    await expect.poll(() => page.url()).toContain('inquiry=inq-dual-modality-gap')

    // 6. Verify live 50-State + D.C. Albers Map (Moran's I / BH-FDR LISA + 2021 NIBRS Coverage + CT-2022 guard)
    await page.getByTestId('question-albers-lisa').click()
    const statesLayer = page.getByTestId('albers-states-layer')
    await expect(statesLayer).toBeVisible()
    await expect(statesLayer.locator('[data-state-abbr]')).toHaveCount(51)
    await expect(page.getByTestId('albers-spatial-map')).toContainText(/Moran/i)
    await expect(page.locator('.narrative-ledger')).toContainText(/Moran/i)

    // 7. Verify live HRDAG MSE Capture-Recapture Massacre Bounds
    await page.getByTestId('question-tulsa-1921-mse').click()
    const mseSvg = page.getByTestId('mse-capture-recapture-chart')
    await expect(mseSvg).toBeVisible()
    await expect(page.locator('#main-monograph-content')).toContainText('1921 Tulsa Race Massacre')
    await expect(page.locator('#main-monograph-content')).toContainText('1885 Rock Springs Massacre')

    // 8. Verify collapsible custom inquiry & live corpus search (hidden by default on landing)
    await expect(page.getByTestId('collapsible-corpus-search-panel')).toHaveCount(0)
    await page.getByTestId('toggle-custom-inquiry-btn').click()
    await expect(page.getByTestId('collapsible-corpus-search-panel')).toBeVisible()
    await page.getByTestId('corpus-search-input').fill('Rosenwald')
    await page.getByTestId('corpus-search-btn').click()
    await expect(page.getByTestId('corpus-search-results')).toContainText(/Rosenwald/i)
    await page.getByTestId('toggle-custom-inquiry-btn').click()

    // 9. Verify newly surfaced Stewardship, Quantitative, and Observatory workbench panels (URL-synced lazy views)
    await page.getByTestId('nav-community').click()
    await expect(page.getByTestId('r3-firewall-browser')).toBeVisible()
    await expect(page.getByTestId('auth-session-panel')).toBeVisible()
    await expect(page.getByTestId('audit-chain-panel')).toBeVisible()
    await page.getByTestId('verify-audit-chain-btn').click()
    await expect(page.getByTestId('audit-chain-verification-result')).toContainText(/Verified/i)
    await expect(page.getByTestId('steward-roster-panel')).toBeVisible()
    await expect(page.getByTestId('manifests-jobs-panel')).toBeVisible()
    await expect(page.getByTestId('stewardship-policies-panel')).toBeVisible()
    await expect(page.getByTestId('multimodal-quarantine-panel')).toBeVisible()
    await expect.poll(() => page.url()).toContain('view=community')

    await page.getByTestId('nav-dynamics').click()
    await expect(page.getByTestId('manski-dataset-selector')).toBeVisible()
    await expect(page.getByTestId('pelt-dataset-selector')).toBeVisible()
    await expect(page.getByTestId('spatial-dataset-selector')).toBeVisible()
    await expect(page.getByTestId('crosswalks-panel')).toBeVisible()
    await expect(page.getByTestId('forecast-scoring-ledger')).toBeVisible()
    await expect.poll(() => page.url()).toContain('view=dynamics')

    await page.getByTestId('nav-explorer').click()
    await expect(page.getByTestId('stratification-observatory-panel')).toBeVisible()
    await expect(page.getByTestId('stratification-mse-panel')).toBeVisible()
    await expect.poll(() => page.url()).toContain('view=explorer')

    // Zero external CDNs and zero runtime/WebGL console errors
    expect(externalRequests).toEqual([])
    expect(consoleErrors).toEqual([])
  })

  test('5. 30-year offline static Pet Rock archival edition via file:// with zero backend server', async ({
    browser,
  }) => {
    test.setTimeout(180_000)
    const tmpRoot = fs.mkdtempSync(path.join(os.tmpdir(), 'sonderance-petrock-e2e-'))
    const dbPath = path.join(tmpRoot, 'petrock_seed.sqlite')
    const casDir = path.join(tmpRoot, 'cas')
    const editionDir = path.join(tmpRoot, 'edition-2026-12')

    const exportEnv = {
      ...process.env,
      SONDERANCE_ENV: 'testing',
      SONDERANCE_DATABASE_URL: `sqlite:///${dbPath}`,
      SONDERANCE_CAS_DIR: casDir,
      SONDERANCE_LLM_PROVIDER: 'none',
    }

    try {
      // Seed isolated full-catalog corpus and export 30-year static Pet-Rock archival edition via CLI
      execFileSync(
        'uv',
        [
          'run',
          'python',
          '-c',
          [
            'from sonderance.config import get_settings',
            'from sonderance.ingestion.full_catalog import seed_full_catalog',
            'from sonderance.kernel.cas import ContentAddressedStore',
            'from sonderance.kernel.db import Base, build_engine, build_session_factory, init_fts5_if_sqlite',
            's = get_settings()',
            'e = build_engine(s.database_url)',
            'Base.metadata.create_all(e)',
            'init_fts5_if_sqlite(e)',
            'sf = build_session_factory(e)',
            'cas = ContentAddressedStore(s.cas_dir)',
            'with sf() as sess:',
            '    seed_full_catalog(sess, cas, include_curated=True, mint_snapshot=True)',
            '    sess.commit()',
          ].join('\n'),
        ],
        { cwd: repoRoot, env: exportEnv, stdio: 'pipe' },
      )

      const exportStdout = execFileSync(
        'uv',
        [
          'run',
          'sonderance-export',
          '--output-dir',
          editionDir,
          '--edition-tag',
          '2026.12-petrock',
        ],
        { cwd: repoRoot, env: exportEnv, encoding: 'utf-8' },
      )
      const exportSummary = JSON.parse(exportStdout) as {
        verified: boolean
        assertion_count: number
      }
      expect(exportSummary.verified).toBe(true)
      expect(exportSummary.assertion_count).toBeGreaterThanOrEqual(20)

      const indexFileUrl = pathToFileURL(path.join(editionDir, 'index.html')).href

      // Open isolated offline browser context blocking all http/https network requests
      const context = await browser.newContext()
      const externalRequests: string[] = []
      await context.route(/^https?:\/\//i, async (route) => {
        externalRequests.push(route.request().url())
        await route.abort()
      })

      const page = await context.newPage()
      await page.goto(indexFileUrl)

      await expect(page.locator('#edition-tag-badge')).toHaveText('2026.12-petrock')
      await expect(page.locator('.offline-pill')).toContainText('100% OFFLINE LONGEVITY')

      // 0. Verify v19 Daylight Porcelain (#F3F1EC) <-> Deep Obsidian (#0A0E12) offline theme toggle + WCAG 2.1 AA
      await expect(page.locator('html')).toHaveAttribute('data-theme', 'light')
      const lightOfflineAxe = await new AxeBuilder({ page })
        .withTags(['wcag2a', 'wcag2aa'])
        .analyze()
      expect(
        lightOfflineAxe.violations.filter((v) =>
          ['critical', 'serious'].includes(v.impact ?? ''),
        ),
      ).toEqual([])

      await page.getByTestId('offline-theme-toggle').click()
      await expect(page.locator('html')).toHaveAttribute('data-theme', 'dark')
      const darkOfflineAxe = await new AxeBuilder({ page })
        .withTags(['wcag2a', 'wcag2aa'])
        .analyze()
      expect(
        darkOfflineAxe.violations.filter((v) =>
          ['critical', 'serious'].includes(v.impact ?? ''),
        ),
      ).toEqual([])
      await page.getByTestId('offline-theme-toggle').click()
      await expect(page.locator('html')).toHaveAttribute('data-theme', 'light')

      // 1A. Offline Quadripartite R3 Firewall (Jacky Liang 2026 + P06) on Tab 1 (#panel-knowledge)
      const offlineR3Svg = page
        .locator('#r3-firewall-container svg[data-chart-kind="r3-quadripartite-firewall"]')
        .first()
      await expect(offlineR3Svg).toBeVisible()
      await expect(page.locator('#r3-firewall-container')).toContainText('P06')
      await expect(page.locator('#r3-firewall-container')).toContainText(/Liang/i)

      // 1B. Offline search & filtering
      await page.locator('#kind-filter').selectOption('ASSERTION')
      await page.locator('#search-input').fill('Rosenwald')
      await expect(page.locator('#search-status-line')).toContainText('matching "Rosenwald"')

      const rosenwaldCard = page.locator('article.card[data-record-kind="ASSERTION"]').first()
      await expect(rosenwaldCard).toBeVisible()
      await expect(rosenwaldCard).toContainText('Rosenwald')

      // 2. Click assertion witness button -> inspect verbatim EvidenceSpan quote, IIIF xywh & Provenance Lineage DAG
      await rosenwaldCard.locator('.inspect-span-btn').first().click()
      await expect(page.locator('#panel-witnesses')).toBeVisible()

      const ackBtn = page.locator('#ack-trauma-span-btn')
      if ((await ackBtn.count()) > 0) {
        await ackBtn.click()
      }

      const witnessPane = page.locator('#witness-detail-pane')
      await expect(witnessPane.locator('blockquote.diplomatic-quote mark')).toContainText(
        'Rosenwald',
      )
      await expect(witnessPane.locator('.iiif-preview-box svg[role="img"]')).toBeVisible()
      await expect(witnessPane.locator('.iiif-preview-box')).toContainText(/xywh=170,400,1150,245/)
      await expect(witnessPane.locator('#witness-citation-preview')).toContainText('@misc')

      await expect(
        page.locator('#provenance-dag-container svg[data-chart-kind="provenance-lineage-dag"]'),
      ).toBeVisible()

      // 3. Offline Quantitative tab: Manski, HonestDiD (0 central line), Dual-Modality, 50-State Albers & HRDAG MSE
      await page.locator('#tab-btn-quantitative').click()
      await expect(page.locator('#panel-quantitative')).toBeVisible()

      const offlineManskiSvg = page
        .locator('svg[data-chart-kind="manski-bounds"][data-forbid-central-line="true"]')
        .first()
      await expect(offlineManskiSvg).toBeVisible()
      expect(await offlineManskiSvg.locator('g.manski-bracket').count()).toBeGreaterThanOrEqual(3)
      await expect(offlineManskiSvg.locator('path')).toHaveCount(0)
      await expect(offlineManskiSvg.locator('polyline')).toHaveCount(0)
      await expect(offlineManskiSvg.locator('line')).toHaveCount(0)
      await expect(offlineManskiSvg.locator('circle')).toHaveCount(0)

      const offlineHonestDidSvg = page
        .locator('svg[data-chart-kind="honest-did"][data-forbid-central-line="true"]')
        .first()
      await expect(offlineHonestDidSvg).toBeVisible()
      await expect(offlineHonestDidSvg.locator('path')).toHaveCount(0)
      await expect(offlineHonestDidSvg.locator('polyline')).toHaveCount(0)
      await expect(offlineHonestDidSvg.locator('line')).toHaveCount(0)
      await expect(offlineHonestDidSvg.locator('circle')).toHaveCount(0)

      await expect(
        page.locator('#dual-modality-container svg[data-chart-kind="dual-modality-gap"]'),
      ).toBeVisible()
      await expect(
        page.locator('#dual-modality-container svg[data-chart-kind="census-taxonomy-breaks"]'),
      ).toBeVisible()

      const offlineAlbersSvg = page.locator(
        '#albers-map-container svg[data-chart-kind="albers-spatial-map"]',
      )
      await expect(offlineAlbersSvg).toBeVisible()
      await expect(offlineAlbersSvg.locator('[data-state-abbr]')).toHaveCount(51)
      await expect(offlineAlbersSvg.locator('[data-treaty-id]')).toHaveCount(3)

      await expect(
        page.locator('svg[data-chart-kind="mse-capture-recapture"]').first(),
      ).toBeVisible()

      const offlineStratSvg = page.locator(
        '#stratification-audit-container svg[data-chart-kind="corpus-stratification"]',
      )
      await expect(offlineStratSvg).toBeVisible()
      await expect(page.locator('#stratification-audit-container')).toContainText(/Shannon|Evenness/i)
      await expect(page.locator('#stratification-audit-container')).toContainText(/HRDAG|MSE/i)

      // Verify Quantitative offline tab passes WCAG 2.1 AA in Dark Mode too
      await page.getByTestId('offline-theme-toggle').click()
      await expect(page.locator('html')).toHaveAttribute('data-theme', 'dark')
      const darkQuantOfflineAxe = await new AxeBuilder({ page })
        .withTags(['wcag2a', 'wcag2aa'])
        .analyze()
      expect(
        darkQuantOfflineAxe.violations.filter((v) =>
          ['critical', 'serious'].includes(v.impact ?? ''),
        ),
      ).toEqual([])
      await page.getByTestId('offline-theme-toggle').click()

      // 4. Cryptographic Integrity Audit tab: MANIFEST.sha256 digests, Merkle proofs & SubtleCrypto file check
      await page.locator('#tab-btn-integrity').click()
      await expect(page.locator('#panel-integrity')).toBeVisible()

      const manifestTable = page.locator('#manifest-digests-table-wrap')
      await expect(manifestTable).toContainText('archive.sqlite')
      await expect(manifestTable).toContainText('knowledge_graph.jsonld')
      await expect(manifestTable).toContainText('index.html')

      const merkleList = page.locator('#merkle-snapshots-list')
      await expect(merkleList).toContainText('Salted Merkle Root (RFC 6962):')
      await merkleList.locator('.verify-merkle-btn').first().click()
      await expect(merkleList.locator('.verify-row.verify-pass').first()).toContainText('VERIFIED:')

      // Verify local MANIFEST.sha256 + archive.sqlite directly inside the offline browser SubtleCrypto auditor
      await page
        .locator('#integrity-file-input')
        .setInputFiles([
          path.join(editionDir, 'MANIFEST.sha256'),
          path.join(editionDir, 'archive.sqlite'),
        ])
      await expect(page.locator('#verification-results')).toContainText('VERIFIED MATCH')
      await expect(page.locator('#verification-results')).toContainText('archive.sqlite')

      // Confirm zero external HTTP/HTTPS requests were attempted by the offline archival reader
      expect(externalRequests).toEqual([])

      await context.close()
    } finally {
      fs.rmSync(tmpRoot, { recursive: true, force: true })
    }
  })
})
