import { readFile } from 'node:fs/promises'
import { join } from 'node:path'
import AxeBuilder from '@axe-core/playwright'
import { expect, test } from '@playwright/test'
import type { Page } from '@playwright/test'
import type { QueryResponse } from '../src/api/client'

const fixtures = [
  { label: 'Start years', file: '01-start-years', type: 'time_series' },
  { label: 'Phases', file: '02-phases', type: 'bar_chart' },
  { label: 'Compare drugs', file: '03-compare-phases', type: 'grouped_bar_chart' },
  { label: 'Recruiting countries', file: '04-recruiting-countries', type: 'bar_chart' },
  { label: 'Sponsor network', file: '05-sponsor-drug-network', type: 'network_graph' },
] as const

const responsePath = (file: string) => new URL(`../../examples/${file}.response.json`, import.meta.url)
const question = (page: Page) => page.getByRole('textbox', { name: 'Your research question' })
const run = (page: Page) => page.getByRole('button', { name: 'Run live' })
const plot = (page: Page) => page.locator('.plot svg path[fill="#2844b9"], .plot svg path[fill="#086d62"]').first()

async function selectRecorded(page: Page, label: string) {
  await page.getByRole('button', { name: label, exact: true }).click()
  await page.getByRole('button', { name: 'View recorded result' }).click()
  await expect(page.getByRole('heading', { name: 'Results', exact: true })).toBeVisible()
  await expect(plot(page)).toBeVisible()
}

test('renders each recorded fixture and preserves chart values and source evidence', async ({ page }) => {
  const errors: string[] = []
  page.on('pageerror', (error) => errors.push(error.message))
  await page.goto('/')
  await expect(page.getByText('Recorded example', { exact: true })).toBeVisible()
  for (const item of fixtures) {
    const expected: QueryResponse = JSON.parse(await readFile(responsePath(item.file), 'utf8'))
    await selectRecorded(page, item.label)
    await expect(page.getByRole('heading', { name: expected.visualization.title, exact: true })).toBeVisible()
    await page.getByRole('button', { name: 'Data', exact: true }).click()
    await expect(page.getByRole('table')).toBeVisible()
    const spec = expected.visualization
    const first = spec.type === 'network_graph' ? spec.data.nodes[0]! : spec.data[0]!
    const value = 'weight' in first ? first.weight : first.trial_count
    await expect(page.locator('tbody tr').first().locator('.numeric')).toHaveText(String(value))
    const open = page.getByRole('button', { name: /View sources for/ }).first()
    await open.focus()
    await page.keyboard.press('Enter')
    const drawer = page.getByRole('dialog', { name: 'Source evidence' })
    await expect(drawer).toBeVisible()
    await expect(drawer.getByRole('button', { name: 'Close evidence' })).toBeFocused()
    const citation = first.citations[0]
    if (citation) {
      await expect(drawer.getByRole('link', { name: /Open NCT/ }).first()).toHaveAttribute('href', citation.url)
      await expect(drawer.getByText(citation.fields[0]!.path, { exact: true }).first()).toBeVisible()
      await expect(drawer.locator('pre').first()).toHaveText(JSON.stringify(citation.fields[0]!.value, null, 2))
    }
    await page.keyboard.press('Escape')
    await expect(drawer).toHaveCount(0)
    await expect(open).toBeFocused()
    if (spec.type === 'network_graph') {
      await page.getByRole('button', { name: 'Relationships', exact: true }).click()
      await expect(page.locator('tbody tr').first().locator('.numeric')).toHaveText(String(spec.data.edges[0]!.weight))
      await page.getByRole('button', { name: /View sources for/ }).first().click()
      await expect(drawer.getByText('Relationship', { exact: true })).toBeVisible()
      await drawer.getByRole('button', { name: 'Close evidence' }).click()
    }
  }
  expect(errors).toEqual([])
})

test('a plotted mark opens the same evidence as its table row', async ({ page }) => {
  await page.goto('/')
  const mark = page.locator('.plot svg path[fill="#2844b9"][stroke="#fff"]').first()
  await mark.click()
  const drawer = page.getByRole('dialog', { name: 'Source evidence' })
  await expect(drawer.getByRole('heading', { name: '2022' })).toBeVisible()
  await expect(drawer.getByRole('link', { name: /Open NCT/ }).first()).toBeVisible()
  await drawer.getByRole('button', { name: 'Close evidence' }).click()
  await expect(page.getByRole('img', { name: 'Distinct studies by study start year' })).toBeFocused()
})

test('graph nodes and edges open their distinct study evidence', async ({ page }) => {
  await page.goto('/')
  await expect(plot(page)).toBeVisible()
  await selectRecorded(page, 'Sponsor network')
  const node = page.locator('.plot svg path[fill="#086d62"]').first()
  await node.click()
  const drawer = page.getByRole('dialog', { name: 'Source evidence' })
  await expect(drawer.getByText('Drug', { exact: true })).toBeVisible()
  await drawer.getByRole('button', { name: 'Close evidence' }).click()
  const edge = page.locator('.plot svg path[stroke="#8f9fc0"]').first()
  await edge.scrollIntoViewIfNeeded()
  const point = await edge.evaluate((element: SVGPathElement) => {
    const mid = element.getPointAtLength(element.getTotalLength() * 0.44)
    const transformed = mid.matrixTransform(element.getScreenCTM()!)
    return { x: transformed.x, y: transformed.y }
  })
  await page.mouse.click(point.x, point.y)
  await expect(drawer.getByText('Relationship', { exact: true })).toBeVisible()
  await expect(drawer.getByRole('heading', { name: /↔/ })).toBeVisible()
})

test('downloads the exact recorded response bytes', async ({ page }) => {
  await page.goto('/')
  const downloadPromise = page.waitForEvent('download')
  await page.getByRole('button', { name: 'JSON download' }).click()
  const download = await downloadPromise
  expect(await readFile((await download.path())!, 'utf8')).toBe(await readFile(responsePath(fixtures[0].file), 'utf8'))
})

test('preserves filters and question through clarification, scope rejection and empty result', async ({ page }) => {
  const captured: QueryResponse = JSON.parse(await readFile(responsePath(fixtures[0].file), 'utf8'))
  const syntheticEmpty = {
    ...captured, visualization: { ...captured.visualization, data: [] },
    meta: { ...captured.meta, no_data: true, category_order: [] },
  }
  let attempt = 0
  await page.route('**/api/v1/query', async (route) => {
    expect(route.request().postDataJSON()).toMatchObject({
      query: 'Research question', filters: { condition: 'melanoma', start_year: 2025 },
    })
    attempt += 1
    if (attempt < 3) {
      await route.fulfill({ status: 422, json: { error: {
        code: attempt === 1 ? 'AMBIGUOUS_QUERY' : 'SCOPE_LIMIT',
        message: 'Check the scope of the requested study cohorts.',
        request_id: 'synthetic-test', clarification: 'Use a smaller date range.',
      } } })
    } else {
      await route.fulfill({ json: syntheticEmpty })
    }
  })
  await page.goto('/')
  await expect(plot(page)).toBeVisible()
  await page.getByText('Filters', { exact: true }).click()
  await page.getByRole('textbox', { name: 'Condition' }).fill('melanoma')
  await page.getByRole('spinbutton', { name: 'From start year' }).fill('2025')
  await page.getByRole('button', { name: 'Phases', exact: true }).click()
  await expect(page.getByText('The recorded example uses its saved scope.')).toBeVisible()
  await page.getByRole('button', { name: 'View recorded result' }).click()
  await expect(page.getByRole('heading', { name: 'Distinct studies by trial phase' })).toBeVisible()
  await expect(page.getByRole('textbox', { name: 'Condition' })).toHaveValue('melanoma')
  await question(page).fill('Research question')
  await run(page).click()
  await expect(page.getByRole('alert')).toContainText('Clarify the question')
  await expect(page.getByRole('heading', { name: 'Previous result' })).toBeVisible()
  await run(page).click()
  await expect(page.getByRole('alert')).toContainText('Narrow the research scope')
  await expect(question(page)).toHaveValue('Research question')
  await expect(page.getByRole('textbox', { name: 'Condition' })).toHaveValue('melanoma')
  await run(page).click()
  await expect(page.getByText('No studies contribute to this result')).toBeVisible()
  await expect(page.getByText('Live result', { exact: true })).toBeVisible()
})

test('cancel is indeterminate and an aborted response never replaces the fresh result', async ({ page }) => {
  let release: () => void = () => {}
  let firstStarted: () => void = () => {}
  const held = new Promise<void>((resolve) => { release = resolve })
  const started = new Promise<void>((resolve) => { firstStarted = resolve })
  const responseText = await readFile(responsePath(fixtures[1].file), 'utf8')
  await page.route('**/api/v1/query', async (route) => {
    if (route.request().postDataJSON().query === 'First question') {
      firstStarted()
      await held
      await route.fulfill({ contentType: 'application/json', body: await readFile(responsePath(fixtures[2].file), 'utf8') }).catch(() => {})
      return
    }
    await route.fulfill({ contentType: 'application/json', body: responseText })
  })
  await page.goto('/')
  await expect(plot(page)).toBeVisible()
  try {
    await question(page).fill('First question')
    await run(page).click()
    await started
    await expect(page.getByText('Running the question and retrieving registry records…')).toBeVisible()
    await expect(page.getByRole('progressbar')).toHaveCount(0)
    await page.getByRole('button', { name: 'Cancel' }).click()
    await expect(page.getByText('Query canceled. You can edit or run it again.')).toBeVisible()
    await question(page).fill('Second question')
    await run(page).click()
    await expect(page.getByText('Live result', { exact: true })).toBeVisible()
  } finally {
    release()
  }
  await expect(page.getByRole('heading', { name: JSON.parse(responseText).visualization.title, exact: true })).toBeVisible()
  await expect(page.getByRole('heading', { name: 'Results', exact: true })).toBeVisible()
})

test('fits desktop, tablet and mobile and has no detected WCAG AA violations', async ({ page }, info) => {
  for (const width of [1440, 768, 375]) {
    await page.setViewportSize({ width, height: 1000 })
    await page.goto('/')
    await expect(plot(page)).toBeVisible()
    await page.evaluate(() => document.fonts.ready)
    expect(await page.evaluate(() => document.documentElement.scrollWidth)).toBe(width)
    await page.screenshot({ path: join(info.outputDir, `explorer-${width}.png`), fullPage: true })
    expect((await new AxeBuilder({ page }).withTags(['wcag2a', 'wcag2aa', 'wcag21aa']).analyze()).violations).toEqual([])
  }
  await page.getByRole('button', { name: 'Data', exact: true }).click()
  await page.getByRole('button', { name: /View sources for/ }).first().click()
  await expect(page.getByRole('dialog')).toBeVisible()
  await page.screenshot({ path: join(info.outputDir, 'evidence-375.png') })
  expect((await new AxeBuilder({ page }).withTags(['wcag2a', 'wcag2aa', 'wcag21aa']).analyze()).violations).toEqual([])
})

test('renders real live responses through the unchanged backend', async ({ page }, info) => {
  test.skip(process.env.TRIALS_LIVE !== '1', 'Requires a running backend with live credentials')
  test.setTimeout(140_000)
  await page.goto('/')
  for (const item of fixtures) {
    await page.getByRole('button', { name: item.label, exact: true }).click()
    const next = page.waitForResponse((response) => response.url().endsWith('/api/v1/query'), { timeout: 65_000 })
    await run(page).click()
    const http = await next
    expect(http.status(), await http.text()).toBe(200)
    const result: QueryResponse = await http.json()
    expect(result.visualization.type).toBe(item.type)
    expect(result.meta.complete).toBe(true)
    await expect(page.getByText('Live result', { exact: true })).toBeVisible()
    await expect(page.getByRole('heading', { name: result.visualization.title, exact: true })).toBeVisible()
    await expect(plot(page)).toBeVisible()
    if (item.file === '05-sponsor-drug-network') {
      await page.screenshot({ path: join(info.outputDir, 'live-network.png'), fullPage: true })
    }
  }
})
