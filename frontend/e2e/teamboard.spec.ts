import { expect, test } from "@playwright/test";

test("sign up, invite, create task, move task, live sync, AI review, and survive reload", async ({
  browser,
}) => {
  const unique = Date.now();
  const ownerEmail = `owner_${unique}@example.com`;
  const memberEmail = `member_${unique}@example.com`;

  const ownerContext = await browser.newContext();
  const ownerPage = await ownerContext.newPage();

  // 1. Sign up owner
  await ownerPage.goto("/signup");
  await ownerPage.getByLabel("Display name").fill("Alice Owner");
  await ownerPage.getByLabel("Email").fill(ownerEmail);
  await ownerPage.getByLabel(/Password/).fill("StrongPass123!");
  await ownerPage.getByRole("button", { name: "Sign up" }).click();
  await expect(ownerPage).toHaveURL(/\/companies/);

  // 2. Create company, create project, and generate single-use invite
  await ownerPage.getByLabel("Company name").fill(`Acme ${unique}`);
  await ownerPage.getByRole("button", { name: "Create company" }).click();
  await ownerPage.getByRole("link", { name: "Open Projects" }).click();
  await ownerPage.getByLabel("Project name").fill("Launch Board");
  await ownerPage.getByRole("button", { name: "Create project" }).click();
  await ownerPage.getByRole("link", { name: "Open Board" }).click();
  await expect(ownerPage).toHaveURL(/\/board/);

  // Open Team & Invites in a second owner tab so the owner board stays open for live-sync check
  const ownerTeamPage = await ownerContext.newPage();
  await ownerTeamPage.goto(ownerPage.url().replace(/\/projects\/.*/, "/settings/members"));
  await ownerTeamPage.getByRole("button", { name: "Create invite link" }).click();
  const inviteCode = ownerTeamPage.locator("code").first();
  await expect(inviteCode).toBeVisible();
  const inviteUrl = (await inviteCode.textContent())?.trim() || "";
  const invitePath = new URL(inviteUrl).pathname;

  // 3. Second browser context signs up and redeems single-use invite
  const memberContext = await browser.newContext({ viewport: { width: 390, height: 844 } });
  const memberPage = await memberContext.newPage();
  await memberPage.goto(invitePath);
  await memberPage.getByRole("link", { name: "Create account" }).click();
  await memberPage.getByLabel("Display name").fill("Bob Member");
  await memberPage.getByLabel("Email").fill(memberEmail);
  await memberPage.getByLabel(/Password/).fill("StrongPass123!");
  await memberPage.getByRole("button", { name: "Sign up" }).click();
  await memberPage.getByRole("button", { name: /Join Acme/ }).click();
  await expect(memberPage).toHaveURL(/\/projects/);

  await memberPage.getByRole("link", { name: "Open Board" }).click();
  await expect(memberPage.getByText("Live")).toBeVisible();
  await expect(ownerPage.getByText("Live")).toBeVisible();

  // 4. Create task (with XSS payload in description) in member mobile browser
  await memberPage.getByLabel("New task title").fill("Ship E2E Task");
  await memberPage
    .getByLabel("New task description")
    .fill("<script>window.__xss=true</script>Safe text");
  await memberPage.getByRole("button", { name: "Add task" }).click();

  const todoCol = memberPage.getByRole("region", { name: "Column To Do" });
  await expect(todoCol.getByText("Ship E2E Task")).toBeVisible();
  // Live sync: appears on owner's board without reload
  await expect(
    ownerPage.getByRole("region", { name: "Column To Do" }).getByText("Ship E2E Task")
  ).toBeVisible({ timeout: 5000 });

  // 5. Move task to "In Progress" and verify live sync + persistence after reload
  const moveSelect = memberPage.getByLabel("Move Ship E2E Task to column");
  const inProgressValue = await moveSelect
    .locator("option", { hasText: "In Progress" })
    .getAttribute("value");
  await moveSelect.selectOption(inProgressValue!);

  await expect(
    memberPage.getByRole("region", { name: "Column In Progress" }).getByText("Ship E2E Task")
  ).toBeVisible();
  await expect(
    ownerPage.getByRole("region", { name: "Column In Progress" }).getByText("Ship E2E Task")
  ).toBeVisible({ timeout: 5000 });

  await memberPage.reload();
  await expect(
    memberPage.getByRole("region", { name: "Column In Progress" }).getByText("Ship E2E Task")
  ).toBeVisible();

  const xssRan = await memberPage.evaluate(() => Boolean((window as any).__xss));
  expect(xssRan).toBe(false);

  // 6. AI Meeting Notes: extract suggested tasks and verify review before saving
  await ownerPage.getByRole("button", { name: "AI: Meeting Notes" }).click();
  await ownerPage
    .getByRole("textbox", { name: "Meeting notes" })
    .fill("- TODO: Prepare live demo script (high, due 2026-12-20)");
  await ownerPage.getByRole("button", { name: "Extract suggested tasks" }).click();
  await expect(ownerPage.getByText("Review Suggestions (1)")).toBeVisible();
  // Not saved to the board yet before clicking Approve
  await expect(
    ownerPage.getByRole("region", { name: "Column To Do" }).getByText("Prepare live demo script")
  ).not.toBeVisible();
  await ownerPage.getByRole("button", { name: /Approve & Create 1 Task/ }).click();
  await expect(
    ownerPage
      .getByRole("region", { name: "Column To Do" })
      .getByRole("button", { name: /^Prepare live demo script/ })
  ).toBeVisible();

  await ownerContext.close();
  await memberContext.close();
});
