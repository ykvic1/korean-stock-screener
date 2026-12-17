const assert = require("node:assert/strict");
const { readFileSync } = require("node:fs");
const { join } = require("node:path");
const { test } = require("node:test");
const vm = require("node:vm");

const html = readFileSync(join(__dirname, "../public_v1/index.html"), "utf8");
const script = html.split("<script>")[1].split("</script>")[0];

function page() {
  const elements = new Map();
  return vm.createContext({
    document: {
      getElementById(id) {
        if (!elements.has(id)) elements.set(id, { addEventListener() {} });
        return elements.get(id);
      },
    },
    // The status is tested directly with fixed times and no data requests.
    fetch: () => new Promise(() => {}),
  });
}

test("shows the deadline until 08:00 KST and signals a delay at the deadline", () => {
  const context = page();
  vm.runInContext(script, context);
  const status = vm.runInContext(`
    data = { next_refresh_due_kst: "2026-12-23T08:00:00+09:00" };
    Date.now = () => Date.parse("2026-12-23T07:59:59+09:00");
    updateStatus();
    const current = $("status").textContent;
    Date.now = () => Date.parse("2026-12-23T08:00:00+09:00");
    updateStatus();
    [current, $("status").textContent];
  `, context);
  assert.match(status[0], /다음 갱신 예정 2026-12-23 08:00 KST/);
  assert.match(status[1], /^갱신 지연/);
});

test("older snapshots without a deadline still display an update status", () => {
  const context = page();
  vm.runInContext(script, context);
  const status = vm.runInContext('data = {}; updateStatus(); $("status").textContent;', context);
  assert.match(status, /다음 갱신 시각 확인 중/);
});
