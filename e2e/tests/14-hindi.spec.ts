// Hindi in the full app, for any login: chosen in Settings, it reaches Today, Medicines, Body, the evening check-in
// and the menus; switched back, English returns; and another login keeps its own language all along. The Hindi
// screens are measured at phone width too, as Hindi runs longer than English.
import { checkLayout } from '../lib/layout.js';
import { expect, test, useApp, type Page } from '../lib/test.js';
import { must } from '../lib/app.js';
import { dialog, goSettings, isPhone, press, toast } from '../lib/ui.js';

test.describe.configure({ mode: 'serial' });

const ROBIN = { name: 'Robin', email: 'robin@example.com', password: 'made-up-robin-password' };
const DEVANAGARI = /[ऀ-ॿ]/;

let sam = '';
const app = useApp('hindi', async (a) => {
  sam = (await a.setUp()).personId;
  const api = await a.as();
  await must(api.post(`/api/people/${sam}/medications`, { data: { name: 'Metformin', kind: 'rx', dose: '500 mg', times: ['08:00'], schedule: null, food: 'after', reminders: true, reason: 'A made-up reason' } }));
  // Another login, looking after Sam's record, in English throughout.
  const acc = await must(api.post('/api/accounts', { data: { email: ROBIN.email, name: ROBIN.name, password: ROBIN.password, is_admin: false, simple_mode: false, person_id: null } }));
  await must(api.put(`/api/people/${sam}/access`, { data: { account_id: (await acc.json()).id, role: 'caregiver', share_sensitive: false } }));
  await api.dispose();
  const robin = await a.as(ROBIN);
  await must(robin.patch('/api/me', { data: { understood: true } }));
  await robin.dispose();
});

/** Around the app in Hindi: the sidebar on a computer, the tab bar and और (More) on a phone. */
async function goHi(page: Page, section: string, behindMore = false): Promise<void> {
  if (!isPhone()) {
    await press(page.getByRole('navigation', { name: 'मुख्य' }).getByRole('link', { name: section, exact: true }));
  } else if (!behindMore) {
    await press(page.getByRole('navigation', { name: 'हिस्से' }).getByRole('link', { name: section, exact: true }));
  } else {
    await press(page.getByRole('navigation', { name: 'हिस्से' }).getByRole('link', { name: 'और', exact: true }));
    await press(page.getByRole('navigation', { name: 'बाकी हिस्से' }).getByRole('link', { name: new RegExp(`^${section}`) }));
  }
}

/** None of these English strings is on screen any more. (The search box, closed, isn't translated yet.) */
async function gone(page: Page, ...english: string[]): Promise<void> {
  for (const s of english) await expect(page.getByText(s, { exact: true }).filter({ visible: true }), `"${s}" is translated`).toHaveCount(0);
}

test('a login switches to हिन्दी in Settings, and Today, Medicines, Body and the check-in follow', async ({ page }) => {
  await app.signIn(page);
  await page.goto(`${app.url}/p/${sam}/today`);
  await expect(page.getByRole('heading', { name: 'Medicines today' })).toBeVisible();
  await goSettings(page, 'You and display');
  const language = page.getByRole('group', { name: /Language/ });
  await expect(language.getByRole('button', { name: 'English' })).toHaveAttribute('aria-pressed', 'true');
  await press(language.getByRole('button', { name: 'हिन्दी' }));

  // Settings itself, and the reminders card on it.
  await expect(page.locator('html')).toHaveAttribute('lang', 'hi');
  await expect(page.getByRole('heading', { name: 'आप और दिखावट', level: 2 })).toBeVisible();
  await expect(page.getByRole('heading', { name: 'सेटिंग्स', level: 1 })).toBeVisible();
  await expect(page.getByRole('heading', { name: 'आपके फ़ोन पर रिमाइंडर' })).toBeVisible();
  await expect(page.getByRole('switch', { name: /^सरल मोड/ })).toBeVisible();
  // The way back is labelled in English too.
  await expect(page.getByRole('group', { name: 'भाषा (Language)' }).getByRole('button', { name: 'हिन्दी' })).toHaveAttribute('aria-pressed', 'true');
  await gone(page, 'You and display', 'Reminders on your phone', 'Simple mode', 'Your account', 'Save name');
  await checkLayout(page, 'settings: you and display, in Hindi', [['English', page.getByRole('group', { name: /Language/ }).getByRole('button', { name: 'English' })]]);
  // It's the login's, kept by the server. (Reloading here is left out: Playwright's WebKit crashes on the next page
  // after reloading Settings reached from More, in English too. Medicines is reloaded below instead.)
  expect((await (await must(page.request.get(`${app.url}/api/me`))).json()).language).toBe('hi');

  // Today, from the menu.
  await goHi(page, 'आज');
  await expect(page.getByRole('heading', { level: 1 })).toHaveText(/^(सुप्रभात|नमस्ते|शुभ संध्या), Sam$/);
  await expect(page.getByText(/^(सोमवार|मंगलवार|बुधवार|गुरुवार|शुक्रवार|शनिवार|रविवार), \d+ /)).toBeVisible();
  const meds = page.getByRole('region', { name: 'आज की दवाइयाँ' });
  await expect(meds.getByText('1 में से 0 ली गईं')).toBeVisible();
  await expect(meds.getByText('सुबह · 08:00')).toBeVisible();
  await expect(meds.getByText('खाने के बाद')).toBeVisible();
  await expect(page.getByRole('heading', { name: 'झट से जोड़ें' })).toBeVisible();
  await gone(page, 'Medicines today', 'How are you today?', 'Quick add', 'All medicines', 'Search or ask…', 'Today');
  await checkLayout(page, 'today, in Hindi', [['the dose', meds.getByRole('button', { name: 'Metformin ली गई, दर्ज करें' })]]);

  // The evening check-in: a face, a symptom and a note.
  const card = page.getByRole('region', { name: 'आज आप कैसे हैं?' });
  await expect(card.getByText('बस कुछ बार छूना है। इसे सिर्फ़ आप देखते हैं।')).toBeVisible();
  await press(card.getByRole('radio', { name: 'अच्छा', exact: true }));
  await expect(card.getByText('और कुछ? यह सब ज़रूरी नहीं।')).toBeVisible();
  await expect(card.getByRole('radiogroup', { name: 'ऊर्जा' })).toBeVisible();
  await press(card.getByRole('button', { name: 'सिरदर्द' }));
  await card.getByRole('textbox', { name: /^नोट/ }).fill('A made-up note');
  await gone(page, 'Symptoms today', 'headache', 'Energy', 'Keep the note private');
  await checkLayout(page, 'the check-in, in Hindi', [['Save', card.getByRole('button', { name: 'सहेजें' }).last()]]);
  await press(card.getByRole('button', { name: 'सहेजें' }).last());
  await toast(page, 'सहेज लिया');
  const done = page.getByRole('region', { name: 'आज आप कैसे हैं?' });
  await expect(done.getByText('आज: अच्छा')).toBeVisible();
  await expect(done.getByText('सिरदर्द', { exact: false })).toBeVisible();
  await expect(done.getByRole('button', { name: 'एक और जोड़ें' })).toBeVisible();

  // Medicines: mark a dose.
  await goHi(page, 'दवाइयाँ', true);
  await expect(page.getByRole('heading', { name: 'दवाइयाँ', level: 1 })).toBeVisible();
  const doses = page.getByRole('region', { name: 'आज', exact: true });
  await expect(doses.getByText('1 में से 0 ली गईं')).toBeVisible();
  const sent = page.waitForResponse((r) => r.url().endsWith('/dose') && r.request().method() === 'POST');
  await press(doses.getByRole('button', { name: 'Metformin ली गई, दर्ज करें' }));
  await expect(doses.getByText('1 में से 1 ली गईं')).toBeVisible();
  expect((await sent).ok()).toBe(true);
  await expect(doses.getByRole('button', { name: 'Metformin ली गई, वापस लें' })).toHaveText('✓ ली गई');
  const med = page.getByRole('article', { name: 'Metformin' });
  await expect(med.getByText('डॉक्टर की लिखी दवा')).toBeVisible();
  await expect(med.getByText('सुबह · 08:00 · खाने के बाद')).toBeVisible();
  await expect(med.getByRole('button', { name: 'खुराक बदलें' })).toBeVisible();
  await expect(page.getByRole('heading', { name: 'अभी चल रही', level: 2 })).toBeVisible();
  await gone(page, 'Current', 'Add medicine', 'Change dose', 'Doses logged', 'Prescription');
  await expect(page.getByRole('button', { name: 'Mark Metformin taken' })).toHaveCount(0);
  await page.reload();
  await expect(page.getByRole('region', { name: 'आज', exact: true }).getByText('1 में से 1 ली गईं'), 'the dose stays marked').toBeVisible();
  await checkLayout(page, 'medicines, in Hindi', [['Add medicine', page.getByRole('button', { name: 'दवा जोड़ें' })]]);

  // The add-a-medicine dialog.
  await press(page.getByRole('button', { name: 'दवा जोड़ें' }).filter({ visible: true }).first());
  const add = dialog(page, 'दवा जोड़ें');
  await expect(add.getByText('कितनी बार')).toBeVisible();
  await press(add.getByRole('button', { name: 'दवा जोड़ें' }));
  await expect(add.getByRole('alert')).toHaveText('दवा का नाम लिखें।');
  await gone(page, 'How often', 'Give the medicine a name.', 'Pack size');
  await checkLayout(page, 'add a medicine, in Hindi', [
    ['its main button', add.getByRole('button', { name: 'दवा जोड़ें' })],
    ['its close button', add.getByRole('button', { name: 'बंद करें', exact: true })],
  ]);
  await press(add.getByRole('button', { name: 'रद्द करें' }));
  await expect(add).toHaveCount(0);

  // Body: add a blood pressure reading, after a mistake said in Hindi.
  await goHi(page, 'शरीर', true);
  await expect(page.getByRole('heading', { name: 'शरीर', level: 1 })).toBeVisible();
  await expect(page.getByRole('heading', { name: 'अभी कोई रीडिंग नहीं' })).toBeVisible();
  await press(page.getByRole('button', { name: 'ब्लड प्रेशर', exact: true }));
  const bp = dialog(page, 'ब्लड प्रेशर जोड़ें');
  await bp.getByRole('spinbutton', { name: /ऊपर वाला/ }).fill('80');
  await bp.getByRole('spinbutton', { name: /नीचे वाला/ }).fill('120');
  await press(bp.getByRole('button', { name: 'सहेजें' }));
  await expect(bp.getByRole('alert')).toHaveText('पहली संख्या (ऊपर वाली) आमतौर पर बड़ी होती है। क्रम जाँच लें।');
  await checkLayout(page, 'add blood pressure, in Hindi', [
    ['its main button', bp.getByRole('button', { name: 'सहेजें' })],
    ['its close button', bp.getByRole('button', { name: 'बंद करें', exact: true })],
  ]);
  await bp.getByRole('spinbutton', { name: /ऊपर वाला/ }).fill('128');
  await bp.getByRole('spinbutton', { name: /नीचे वाला/ }).fill('82');
  await press(bp.getByRole('button', { name: 'सहेजें' }));
  await expect(bp).toHaveCount(0);
  await toast(page, 'ब्लड प्रेशर सहेज लिया');
  const cards = page.getByRole('group', { name: 'चार्ट के लिए रीडिंग चुनें' });
  await expect(cards.getByText('128/82')).toBeVisible();
  await expect(cards.getByText('1 रीडिंग', { exact: false })).toBeVisible();
  await expect(page.getByRole('heading', { name: 'हाल की रीडिंग' })).toBeVisible();
  await expect(page.getByText('1 रीडिंग का औसत: 128/82 mmHg')).toBeVisible();
  await gone(page, 'Body', 'Add reading', 'Recent readings', 'Journal', 'Note a symptom', 'Blood pressure');
  await checkLayout(page, 'body, in Hindi', [['Add reading', page.getByRole('button', { name: 'रीडिंग जोड़ें' })]]);

  // No placeholder left unfilled anywhere on the way.
  await expect(page.locator('body')).not.toContainText(/\{\w+\}|undefined/);
});

test('the emergency card\'s page is in Hindi, and the card itself stays in English for whoever reads it', async ({ page }) => {
  await app.signIn(page);
  await page.goto(`${app.url}/p/${sam}/emergency`);
  await expect(page.getByRole('heading', { name: 'आपातकालीन कार्ड', level: 1 })).toBeVisible();
  await expect(page.getByRole('button', { name: 'प्रिंट करें' })).toBeVisible();
  await expect(page.getByText('कार्ड खुद अंग्रेज़ी में ही रहता है, ताकि कोई भी डॉक्टर या पैरामेडिक उसे पढ़ सके।')).toBeVisible();
  await expect(page.getByRole('switch', { name: 'बिना इंटरनेट के खोलने के लिए इसकी एक कॉपी इस डिवाइस पर रखें' })).toBeVisible();
  await expect(page.getByText(/^कार्ड पूरा करने के लिए .*जोड़ें।/)).toBeVisible();
  await gone(page, 'Emergency card', 'Print', 'Wallet size', 'Full page', 'Open the profile');
  // What a paramedic reads: English, on the wallet card and on the full page.
  const wallet = page.getByLabel('Wallet card, front and back');
  for (const text of ['Medical information', 'Allergies', 'Current medicines', 'In an emergency call']) await expect(wallet).toContainText(text);
  await expect(wallet).not.toContainText(DEVANAGARI);
  await checkLayout(page, 'the emergency card, in Hindi', [['Print', page.getByRole('button', { name: 'प्रिंट करें' })]]);
  await press(page.getByRole('group', { name: 'आकार' }).getByRole('button', { name: 'पूरा पेज' }));
  const a4 = page.getByRole('article', { name: 'Emergency information, full page' });
  await expect(a4).toContainText('Emergency medical information');
  await expect(a4).not.toContainText(DEVANAGARI);
  await expect(page.locator('body')).not.toContainText(/\{\w+\}|undefined/);
  // The language is remembered on this device, for the cards that open with no connection.
  expect(await page.evaluate(() => localStorage.getItem('tabberhealth.lang'))).toBe('hi');
});

test('switching back restores English', async ({ page }) => {
  await app.signIn(page);
  await page.goto(`${app.url}/settings/display`);
  await expect(page.locator('html')).toHaveAttribute('lang', 'hi');
  await press(page.getByRole('group', { name: 'भाषा (Language)' }).getByRole('button', { name: 'English' }));
  await expect(page.locator('html')).toHaveAttribute('lang', 'en');
  await expect(page.getByRole('heading', { name: 'You and display', level: 2 })).toBeVisible();
  expect(await page.evaluate(() => localStorage.getItem('tabberhealth.lang'))).toBe('en');
  await expect(page.getByRole('heading', { name: 'Reminders on your phone' })).toBeVisible();
  await gone(page, 'आप और दिखावट', 'सेटिंग्स');

  await page.goto(`${app.url}/p/${sam}/today`);
  await expect(page.getByRole('region', { name: 'Medicines today' }).getByText('1 of 1 taken')).toBeVisible();
  await expect(page.getByRole('region', { name: 'How are you today?' }).getByText('Today: good')).toBeVisible();
  await expect(page.locator('body'), 'no Hindi left on Today').not.toContainText(DEVANAGARI);
  await page.goto(`${app.url}/p/${sam}/medicines`);
  await expect(page.getByRole('heading', { name: 'Current', level: 2 })).toBeVisible();
  await expect(page.getByRole('button', { name: 'Metformin taken, undo' }).filter({ visible: true })).toBeVisible();
  await expect(page.locator('body'), 'no Hindi left on Medicines').not.toContainText(DEVANAGARI);
  await page.goto(`${app.url}/p/${sam}/body`);
  await expect(page.getByRole('group', { name: 'Choose a reading to chart' }).getByText('128/82')).toBeVisible();
  await expect(page.locator('body'), 'no Hindi left on Body').not.toContainText(DEVANAGARI);
});

test('another login stays in English while this one reads Hindi', async ({ page, anotherSession }) => {
  await app.signIn(page);
  await must(page.request.patch(`${app.url}/api/me`, { data: { language: 'hi' } }));
  await page.goto(`${app.url}/p/${sam}/today`);
  await expect(page.getByRole('heading', { name: 'आज की दवाइयाँ' })).toBeVisible();

  const other = await anotherSession();
  await app.signIn(other, ROBIN);
  await other.goto(`${app.url}/p/${sam}/today`);
  await expect(other.getByRole('heading', { name: 'Medicines today' })).toBeVisible();
  await expect(other.locator('html')).toHaveAttribute('lang', 'en');
  await expect(other.getByText("Sam's record ·", { exact: false })).toBeVisible();
  await expect(other.locator('body')).not.toContainText(DEVANAGARI);
  await other.goto(`${app.url}/settings/display`);
  await expect(other.getByRole('group', { name: 'Language' }).getByRole('button', { name: 'English' })).toHaveAttribute('aria-pressed', 'true');

  // and the first is still in Hindi
  await page.reload();
  await expect(page.getByRole('heading', { name: 'आज की दवाइयाँ' })).toBeVisible();
  await must(page.request.patch(`${app.url}/api/me`, { data: { language: 'en' } }));
});

test('the rest of the app reads Hindi too: Records, Labs, Visits, Profile, Settings and quick entry', async ({ page }) => {
  await app.signIn(page);
  await must(page.request.patch(`${app.url}/api/me`, { data: { language: 'hi' } }));
  for (const [path, english] of [
    ['records', 'Records'],
    ['labs', 'Labs'],
    ['visits', 'Visits'],
    ['profile', 'Profile'],
  ] as const) {
    await page.goto(`${app.url}/p/${sam}/${path}`);
    const h1 = page.getByRole('heading', { level: 1 }).first();
    await expect(h1, `${english} has a heading`).toBeVisible();
    await expect(h1, `${english}'s heading is in Hindi`).toContainText(DEVANAGARI);
    await gone(page, english);
    await checkLayout(page, `${english} in Hindi`);
  }
  await page.goto(`${app.url}/p/${sam}/today`);
  await expect(page.getByRole('textbox', { name: 'जो हुआ, लिखें' })).toBeVisible();
  await page.goto(`${app.url}/settings`);
  await expect(page.getByRole('heading', { level: 2 }).first()).toContainText(DEVANAGARI);
  await must(page.request.patch(`${app.url}/api/me`, { data: { language: 'en' } }));
});
