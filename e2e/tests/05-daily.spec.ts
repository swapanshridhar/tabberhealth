// The everyday: medicines and doses, weight and blood pressure, a check-in, a visit and its prep sheet, a reminder.
import { expect, test, useApp } from '../lib/test.js';
import { dialog, go, press, toast } from '../lib/ui.js';

test.describe.configure({ mode: 'serial' });

let sam = '';
const app = useApp('daily', async (a) => {
  sam = (await a.setUp()).personId;
});

test.beforeEach(async ({ page }) => {
  await app.signIn(page);
});

test('add a medicine with a schedule and before/after food; mark a dose; stop it', async ({ page }) => {
  await page.goto(`${app.url}/p/${sam}/today`);
  await go(page, 'Medicines');
  await expect(page.getByRole('heading', { name: 'No medicines yet' })).toBeVisible();
  await press(page.getByRole('button', { name: 'Add medicine' }));
  const d = dialog(page, 'Add a medicine');
  // A name is needed.
  await press(d.getByRole('button', { name: 'Add medicine' }));
  await expect(d.getByRole('alert').getByText('Give the medicine a name.')).toBeVisible();

  await d.getByRole('combobox', { name: /^Name/ }).fill('Metformin');
  await d.getByRole('textbox', { name: /^Dose/ }).fill('500 mg');
  await d.getByLabel('How often').selectOption('daily');
  // Morning is on by default; add the evening.
  await press(d.getByRole('button', { name: /Evening/ }));
  await d.getByLabel(/^Food/).selectOption('after');
  await d.getByRole('textbox', { name: /^Why/ }).fill('Made-up reason');
  await press(d.getByRole('button', { name: 'Add medicine' }));
  await toast(page, 'Metformin added');
  await expect(d).toHaveCount(0);

  const med = page.getByRole('article', { name: 'Metformin' });
  await expect(med.getByRole('heading', { name: /Metformin/ })).toBeVisible();
  await expect(med.getByText(/after food/i)).toBeVisible();
  await expect(med.getByText('Made-up reason')).toBeVisible();

  // Mark a dose, and undo it.
  const doses = page.getByRole('region', { name: 'Today' });
  await expect(doses.getByText('0 of 2 taken')).toBeVisible();
  await press(doses.getByRole('button', { name: 'Mark Metformin taken' }).first());
  await expect(doses.getByText('1 of 2 taken')).toBeVisible();
  // Undo, then mark it again at once, with the undo slow to arrive as on a poor connection: the two must be handled in
  // the order they were tapped, or the dose ends up not taken.
  await page.route('**/dose', async (r) => {
    if (r.request().postDataJSON()?.status === 'undo') await new Promise((ok) => setTimeout(ok, 1500));
    await r.continue();
  });
  const settled = (status: string) =>
    page.waitForResponse((r) => r.url().endsWith('/dose') && r.request().postDataJSON()?.status === status);
  const both = Promise.all([settled('undo'), settled('taken')]);
  await press(doses.getByRole('button', { name: 'Metformin taken, undo' }));
  await expect(doses.getByText('0 of 2 taken')).toBeVisible();
  await press(doses.getByRole('button', { name: 'Mark Metformin taken' }).first());
  await expect(doses.getByText('1 of 2 taken')).toBeVisible();
  await both;
  await page.unroute('**/dose');
  await page.reload();
  await expect(page.getByRole('region', { name: 'Today' }).getByText('1 of 2 taken'), 'it stays after a reload').toBeVisible();

  // And it's on Today's page.
  await go(page, 'Today');
  const onToday = page.getByRole('region', { name: 'Medicines today' });
  await expect(onToday.getByText('1 of 2 taken')).toBeVisible();
  await expect(onToday.getByText('Metformin 500 mg').first()).toBeVisible();

  // Change the dose: the old one is kept in the history.
  await go(page, 'Medicines');
  await press(med.getByRole('button', { name: 'Change dose' }));
  const ch = dialog(page, 'Change Metformin');
  await ch.getByRole('textbox', { name: 'New dose' }).fill('850 mg');
  await press(ch.getByRole('button', { name: /Save|Change/ }).last());
  await toast(page, 'Dose changed.');
  await expect(med.getByText('850 mg')).toBeVisible();

  // Stop it.
  await press(med.getByRole('button', { name: 'Stop' }));
  const st = dialog(page, 'Stop Metformin');
  await press(st.getByRole('radio').first());
  await press(st.getByRole('button', { name: 'Stop medicine' }));
  await toast(page, 'Metformin stopped');
  await expect(st).toHaveCount(0);
  const past = page.getByRole('region', { name: 'Past' });
  await expect(past.getByText('Metformin 850 mg')).toBeVisible();
  await expect(past.getByText('Metformin 500 mg'), 'the old dose stays in the history').toBeVisible();
  await expect(page.getByRole('article', { name: 'Metformin' })).toHaveCount(0);
  await expect(page.getByRole('heading', { name: 'No medicines yet' })).toBeVisible();
});

test('add weight and blood pressure', async ({ page }) => {
  await page.goto(`${app.url}/p/${sam}/today`);
  await go(page, 'Body');
  await expect(page.getByRole('heading', { name: 'No readings yet' })).toBeVisible();
  await press(page.getByRole('button', { name: 'Add today’s weight' }));
  const w = dialog(page, 'Add weight');
  await press(w.getByRole('button', { name: 'Save' }));
  await expect(w.getByRole('alert').getByText('Enter a number.')).toBeVisible();
  await w.getByRole('spinbutton', { name: 'Weight' }).fill('72.5');
  await press(w.getByRole('button', { name: 'Save' }));
  await expect(w).toHaveCount(0);
  const cards = page.getByRole('group', { name: 'Choose a reading to chart' });
  await expect(cards.getByText('72.5')).toBeVisible();

  await press(page.getByRole('button', { name: 'Blood pressure', exact: true }));
  const b = dialog(page, /Add blood pressure/i);
  await b.getByRole('spinbutton', { name: /Systolic/ }).fill('80');
  await b.getByRole('spinbutton', { name: /Diastolic/ }).fill('120');
  await press(b.getByRole('button', { name: 'Save' }));
  await expect(b.getByRole('alert').getByText('The first number (systolic) is usually the larger one.', { exact: false })).toBeVisible();
  await b.getByRole('spinbutton', { name: /Systolic/ }).fill('128');
  await b.getByRole('spinbutton', { name: /Diastolic/ }).fill('82');
  await press(b.getByRole('button', { name: 'Save' }));
  await expect(b).toHaveCount(0);
  await expect(cards.getByText('128/82')).toBeVisible();
  await page.reload();
  await expect(page.getByRole('group', { name: 'Choose a reading to chart' }).getByText('128/82')).toBeVisible();
});

test('a check-in, with a face, a symptom and a note', async ({ page }) => {
  await page.goto(`${app.url}/p/${sam}/today`);
  const card = page.getByRole('region', { name: 'How are you today?' });
  await press(card.getByRole('radio', { name: /Good/ }).first());
  await expect(card.getByRole('radiogroup', { name: 'Energy' }), 'a face opens the rest at once').toBeVisible();
  // on a phone the rest runs long, so a second Save sits under the faces
  await expect(card.getByRole('button', { name: 'Save' })).toHaveCount(page.viewportSize()!.width <= 600 ? 2 : 1);
  await press(card.getByRole('button', { name: 'headache' }));
  await card.getByRole('textbox', { name: /^Note/ }).fill('A made-up note');
  await press(card.getByRole('button', { name: 'Save' }).last());
  await toast(page, 'Saved');
  const done = page.getByRole('region', { name: 'How are you today?' });
  await expect(done.getByText(/Today: /)).toBeVisible();
  await expect(done.getByText('headache', { exact: false })).toBeVisible();
  await page.reload();
  await expect(page.getByRole('region', { name: 'How are you today?' }).getByText(/Today: /), 'it stays after a reload').toBeVisible();
});

test('add a visit, add a question, open its prep sheet', async ({ page }) => {
  await page.goto(`${app.url}/p/${sam}/today`);
  await go(page, 'Visits');
  await expect(page.getByRole('heading', { name: 'No visits coming up' })).toBeVisible();
  await press(page.getByRole('button', { name: 'Add visit' }));
  const d = dialog(page, 'Add a visit');
  await press(d.getByRole('button', { name: 'Add visit' }));
  await expect(d.getByRole('alert').getByText('Who is the visit with?')).toBeVisible();
  await d.getByRole('textbox', { name: /^With/ }).fill('Dr Morgan Demo');
  await d.getByRole('combobox', { name: 'Specialty' }).fill('Cardiology');
  await d.getByRole('textbox', { name: /^Reason/ }).fill('Lipid follow-up');
  await press(d.getByRole('button', { name: 'Add visit' }));
  await toast(page, 'Visit with Dr Morgan Demo added');
  await expect(d).toHaveCount(0);

  const coming = page.getByRole('region', { name: 'Coming up' });
  await press(coming.getByRole('link', { name: /Dr Morgan Demo/ }));
  await expect(page.getByRole('heading', { name: 'Dr Morgan Demo', level: 1 })).toBeVisible();

  const qs = page.getByRole('region', { name: 'Questions for this visit' });
  await qs.getByRole('textbox', { name: 'New question' }).fill('Should anything change?');
  await press(qs.getByRole('button', { name: 'Add', exact: true }));
  await expect(qs.getByText('Should anything change?')).toBeVisible();
  await expect(qs.getByRole('button', { name: 'Delete question: Should anything change?' })).toBeVisible();

  await press(page.getByRole('link', { name: 'Prepare' }));
  await expect(page).toHaveURL(/\/prep$/);
  const sheet = page.getByRole('article', { name: 'Visit preparation sheet' });
  await expect(sheet.getByRole('heading', { name: 'Sam', level: 1 })).toBeVisible();
  await expect(sheet.getByText('Should anything change?')).toBeVisible();
  await expect(sheet.getByText('Dr Morgan Demo').first()).toBeVisible();
});

test('add a reminder and finish it', async ({ page }) => {
  await page.goto(`${app.url}/p/${sam}/visits`);
  await press(page.getByRole('region', { name: 'Coming up' }).getByRole('link', { name: /Dr Morgan Demo/ }));
  const fu = page.getByRole('region', { name: 'Follow-ups' });
  await press(fu.getByRole('button', { name: /Add( a)? follow-up/i }));
  await fu.getByRole('textbox', { name: 'Follow-up' }).fill('Repeat lipid panel');
  // Today lists what's due in the next 60 days.
  await fu.getByLabel('Due on').fill(new Date(Date.now() + 14 * 86400_000).toISOString().slice(0, 10));
  await press(fu.getByRole('button', { name: /^Save/ }));
  await toast(page, /A reminder is set/);

  await go(page, 'Today');
  const coming = page.getByRole('region', { name: 'Coming up' });
  await expect(coming.getByText('Repeat lipid panel')).toBeVisible();
  await press(coming.getByRole('button', { name: /Mark .*Repeat lipid panel.* done/ }));
  await toast(page, 'Marked done');
  await expect(coming.getByText('Repeat lipid panel')).toHaveCount(0);
  await page.reload();
  await expect(page.getByRole('region', { name: 'Coming up' }).getByRole('button', { name: /Repeat lipid panel/ })).toHaveCount(0);
});
