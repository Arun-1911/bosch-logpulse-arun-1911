import { expect, test } from "@playwright/test";

/** The advisor through the browser, in offline mode (the config forces it: tests never call a paid API). */

test("an incident question is answered with checked citations that open the cited view", async ({ page }) => {
  await page.goto("/root-cause?ds=openstack");
  const first = page.getByTestId("rca-list").getByRole("button").first();
  const incident = (await first.textContent())?.match(/INC-\d+/)?.[0];
  expect(incident).toBeTruthy();

  await page.goto("/advisor?ds=openstack");
  await expect(page.getByTestId("advisor-status")).toContainText("offline");
  await page.getByLabel("Question").fill(`Why did ${incident} happen?`);
  await page.getByRole("button", { name: "Ask" }).click();

  const answer = page.getByTestId("answer");
  await expect(answer).toBeVisible();
  await expect(answer.getByText(/✓ grounded · \d+ citations?/)).toBeVisible();
  await expect(answer.getByTestId("invalid-citation")).toHaveCount(0);
  await expect(answer.getByText("Offline advisor")).toBeVisible();

  const chip = answer.getByTestId("citation").first();
  await expect(chip).toHaveAttribute("href", `/root-cause?ds=openstack&incident=${incident}`);
  await chip.click();
  await expect(page).toHaveURL(new RegExp(`/root-cause\\?ds=openstack&incident=${incident}`));
  await expect(page.getByTestId("rca-detail")).toContainText(incident!);
});

test("suggested questions are answered for each dataset and stay grounded", async ({ page }) => {
  for (const ds of ["openstack", "bgl"]) {
    await page.goto(`/advisor?ds=${ds}`);
    const questions = [
      "Give me a summary",
      "What should we do?",
      "What is the risk right now?",
      "How long do incidents take to clear?",
    ];
    for (const q of questions) {
      await page.getByRole("button", { name: q }).click();
    }
    const answers = page.getByTestId("answer");
    await expect(answers).toHaveCount(questions.length);
    for (const a of await answers.all()) {
      await expect(a.getByText(/✓ (grounded|makes no claims)/)).toBeVisible();
    }
  }
});

test("a question the stored results cannot answer is declined", async ({ page }) => {
  await page.goto("/advisor?ds=bgl");
  await page.getByLabel("Question").fill("What is the CPU usage on the nodes?");
  await page.keyboard.press("Enter");
  const answer = page.getByTestId("answer");
  await expect(answer).toContainText("I can't answer that from the stored results");
  await expect(answer.getByText("declined: not in the stored results")).toBeVisible();
  await expect(answer.getByTestId("citation")).toHaveCount(0);
});
