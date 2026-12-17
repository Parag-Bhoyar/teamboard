import { expect, test } from "@playwright/test";

test("sign up, invite, create task, move task, and survive reload", async ({ browser }) => {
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

  // 2. Create company and generate single-use invite
  await ownerPage.getByLabel("Company name").fill(`Acme ${unique}`);
  await ownerPage.getByRole("button", { name: "Create company" }).click();
  await ownerPage.getByRole("link", { name: "Manage Team" }).click();

  await ownerPage.getByRole("button", { name: "Create invite link" }).click();
  const inviteCode = ownerPage.locator("code").first();
  await expect(inviteCode).toBeVisible();
  const inviteUrl = (await inviteCode.textContent())?.trim() || "";
  const invitePath = new URL(inviteUrl).pathname;

  // 3. Second browser context signs up and redeems single-use invite
  const memberContext = await browser.newContext();
  const memberPage = await memberContext.newPage();
  await memberPage.goto(invitePath);
  await memberPage.getByRole("link", { name: "Create account" }).click();
  await memberPage.getByLabel("Display name").fill("Bob Member");
  await memberPage.getByLabel("Email").fill(memberEmail);
  await memberPage.getByLabel(/Password/).fill("StrongPass123!");
  await memberPage.getByRole("button", { name: "Sign up" }).click();
  await memberPage.getByRole("button", { name: /Join Acme/ }).click();
  await expect(memberPage).toHaveURL(/\/projects/);

  // 4. Create project & task (with XSS payload in description to verify plain-text rendering)
  await memberPage.getByLabel("Project name").fill("Launch Board");
  await memberPage.getByRole("button", { name: "Create project" }).click();
  await memberPage.getByRole("link", { name: "Open Board" }).click();
  await expect(memberPage).toHaveURL(/\/board/);

  await memberPage.getByLabel("New task title").fill("Ship E2E Task");
  await memberPage
    .getByLabel("New task description")
    .fill("<script>window.__xss=true</script>Safe text");
  await memberPage.getByRole("button", { name: "Add task" }).click();

  const todoCol = memberPage.getByRole("region", { name: "Column To Do" });
  await expect(todoCol.getByText("Ship E2E Task")).toBeVisible();

  // 5. Move task to "In Progress" and verify persistence after page reload
  const moveSelect = memberPage.getByLabel("Move Ship E2E Task to column");
  const inProgressValue = await moveSelect
    .locator("option", { hasText: "In Progress" })
    .getAttribute("value");
  await moveSelect.selectOption(inProgressValue!);

  const inProgressCol = memberPage.getByRole("region", { name: "Column In Progress" });
  await expect(inProgressCol.getByText("Ship E2E Task")).toBeVisible();

  await memberPage.reload();
  await expect(
    memberPage.getByRole("region", { name: "Column In Progress" }).getByText("Ship E2E Task")
  ).toBeVisible();

  const xssRan = await memberPage.evaluate(() => Boolean((window as any).__xss));
  expect(xssRan).toBe(false);

  await ownerContext.close();
  await memberContext.close();
});
