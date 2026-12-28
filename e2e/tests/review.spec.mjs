// The review page with the made-up accounts and briefs that were written before (data/demo_briefs.jsonl).
import AxeBuilder from '@axe-core/playwright'
import { expect, test } from '@playwright/test'

const list = async (request) => (await request.get('/api/accounts')).json()
const account = async (request, id) => (await request.get(`/api/accounts/${id}`)).json()

/** Opens the account with the most updates to decide. */
async function open(page, request, name = 'Robin') {
  const [first] = await list(request)
  expect(first.pending).toBeGreaterThan(0)
  await page.goto(`/#${first.id}`)
  if (name) await page.getByLabel('Your name').fill(name)
  await expect(page.getByRole('heading', { level: 2, name: first.name })).toBeVisible()
  return first.id
}
const cards = (page) => page.getByRole('group', { name: /^Update of/ })

test('without a name nothing can be decided, and looking writes nothing', async ({ page, request }) => {
  const id = await open(page, request, '')
  const before = await account(request, id)
  await expect(page.getByText('Enter your name at the top to decide.')).toBeVisible()
  await expect(cards(page).first().getByRole('button', { name: /^Write/ })).toBeDisabled()
  await expect(cards(page).first().getByRole('button', { name: 'Reject' })).toBeDisabled()
  await expect(cards(page).first().locator('q')).not.toBeEmpty() // the source is on the card
  const after = await account(request, id)
  expect(after.crm).toEqual(before.crm)
  expect(after.audit).toEqual([])
  const direct = await request.post(`/api/updates/${before.updates[0].id}`, {
    data: { decision: 'approve', by: ' ' },
  })
  expect(direct.status()).toBe(422)
})

test('approve writes the value once, also when it is sent twice', async ({ page, request }) => {
  const id = await open(page, request)
  const { updates, audit } = await account(request, id)
  const [u] = updates
  await cards(page).first().getByRole('button', { name: /^Write/ }).dblclick()
  await expect(cards(page)).toHaveCount(updates.length - 1)
  const again = await request.post(`/api/updates/${u.id}`, { data: { decision: 'approve', by: 'Kim' } })
  expect(again.status()).toBe(409)
  const after = await account(request, id)
  expect(after.crm[u.field]).toBe(u.new_value)
  expect(after.audit).toHaveLength(audit.length + 1)
  expect(after.audit[0]).toMatchObject({ field: u.field, new_value: u.new_value, actor: 'Robin' })
  await page.getByText(/^CRM changes/).click()
  await expect(page.getByText('approved by Robin').first()).toBeVisible()
})

test('reject writes nothing', async ({ page, request }) => {
  const id = await open(page, request)
  const before = await account(request, id)
  await cards(page).first().getByRole('button', { name: 'Reject' }).click()
  await expect(cards(page)).toHaveCount(before.updates.length - 1)
  const after = await account(request, id)
  expect(after.crm).toEqual(before.crm)
  expect(after.audit).toEqual(before.audit)
})

test('edit first, then write: junk is refused, the new value is written', async ({ page, request }) => {
  let found
  for (const a of await list(request)) {
    const { updates } = await account(request, a.id)
    const u = updates.find((x) => x.field === 'seats' || x.field === 'budget')
    if (u) found ??= { id: a.id, u }
  }
  await page.goto(`/#${found.id}`)
  await page.getByLabel('Your name').fill('Robin')
  const card = page.getByRole('group', { name: found.u.field === 'seats' ? /Seats/ : /Budget/ })
  await card.getByRole('button', { name: 'Edit' }).click()
  await card.getByLabel('New value').fill('plenty')
  await card.getByRole('button', { name: 'Write this value' }).click()
  await expect(page.getByRole('alert')).toContainText('is not a value for this field')
  expect((await account(request, found.id)).crm[found.u.field]).toBe(found.u.old_value)
  await card.getByLabel('New value').fill('123')
  await card.getByRole('button', { name: 'Write this value' }).click()
  await expect(card).toHaveCount(0)
  const after = await account(request, found.id)
  expect(after.crm[found.u.field]).toBe('123')
  expect(after.audit[0].new_value).toBe('123')
})

test('when the server is away, the card stays and the page says so', async ({ page, request }) => {
  const id = await open(page, request)
  const { updates } = await account(request, id)
  await page.route('**/api/updates/*', (r) => r.abort())
  await cards(page).first().getByRole('button', { name: 'Reject' }).click()
  await expect(page.getByRole('alert')).toContainText('can’t be reached')
  await expect(cards(page)).toHaveCount(updates.length)
})

for (const colorScheme of ['light', 'dark']) {
  test(`no accessibility findings at 320 pixels, ${colorScheme}`, async ({ page, request }) => {
    await page.emulateMedia({ colorScheme })
    await page.setViewportSize({ width: 320, height: 800 })
    const check = async () => {
      const r = await new AxeBuilder({ page })
        .withTags(['wcag2a', 'wcag2aa', 'wcag21a', 'wcag21aa', 'wcag22aa'])
        .analyze()
      expect(r.violations.map((v) => `${v.id}: ${v.nodes[0].html}`)).toEqual([])
      expect(await page.evaluate(() => document.documentElement.scrollWidth)).toBeLessThanOrEqual(320)
    }
    await page.goto('/')
    await expect(page.getByRole('link').first()).toBeVisible()
    await check()
    await open(page, request)
    await cards(page).first().getByRole('button', { name: 'Edit' }).click()
    await page.getByText(/^CRM changes/).click()
    await page.getByText(/^All messages/).click()
    await check()
    await page.getByRole('link', { name: 'Messages without an account' }).click()
    await expect(page.getByRole('heading', { name: 'Messages without an account' })).toBeVisible()
    await check()
  })
}
