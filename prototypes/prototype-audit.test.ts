// Sandbox prototypes from the 2026-12-18 unit-test audit.
// Each test targets a mutation that survived the existing 18 tests.
// Not delivered to the project. Copy into sandbox/test/ to run.
import { spawn } from "node:child_process";
import { chmodSync, mkdirSync, mkdtempSync, writeFileSync } from "node:fs";
import { tmpdir } from "node:os";
import { dirname, join } from "node:path";
import { fileURLToPath } from "node:url";
import { afterEach, beforeEach, describe, expect, it } from "vitest";
import { loadConfig, type Config } from "../src/config.js";
import { LinearClient } from "../src/linear.js";
import { runCheck } from "../src/poll.js";
import { ensureInitialized, loadEvents, saveEvents, saveWatcher } from "../src/store.js";
import { stopWatcher, watcherStatus } from "../src/watcher.js";

const here = dirname(fileURLToPath(import.meta.url));
const fakeLinear = join(here, "fixtures", "fake-linear.mjs");
chmodSync(fakeLinear, 0o755);
const VIEWER = { id: "viewer-1", name: "<author>", email: "fake@example.com" };
const OTHER = "other-1";

function issue(identifier: string, status: string) {
  return {
    id: `uuid-${identifier}`, identifier, title: `Title ${identifier}`, status,
    statusType: status === "Backlog" || status === "Agent-idle" ? "backlog" : "started",
    url: `https://linear.app/<workspace>/issue/${identifier}`, project: "proj",
    assignee: "<author>", assigneeId: VIEWER.id, priorityName: "High",
    description: `Desc ${identifier}`,
  };
}
function comment(id: string, authorId: string, createdAt: string) {
  return { id, author: authorId === VIEWER.id ? "<author>" : "Reviewer", authorId, body: `body ${id}`, url: `https://example.com/${id}`, createdAt };
}

let home: string;
let dataPath: string;
function writeData(data: Record<string, unknown>) {
  writeFileSync(dataPath, JSON.stringify({ viewer: VIEWER, authOk: true, statuses: [{ name: "Backlog", type: "backlog" }], issues: [], comments: {}, ...data }));
}
function makeConfig(overrides: Record<string, unknown> = {}): Config {
  mkdirSync(home, { recursive: true });
  writeFileSync(join(home, "config.json"), JSON.stringify({
    linearBin: fakeLinear, linearWorkdir: home, intervalSeconds: 300, team: "NIN",
    oldMapPath: null, binLinkPath: join(home, "bin", "adpc-muse"),
    customSkillsDir: join(home, "custom-skills"),
    systemdUserDir: join(home, "systemd-user"), systemdSystemDir: join(home, "systemd-system"),
    ...overrides,
  }));
  process.env.ADPC_MUSE_HOME = home;
  return loadConfig({ ADPC_MUSE_HOME: home }).config;
}
beforeEach(() => {
  home = mkdtempSync(join(tmpdir(), "adpc-proto-"));
  dataPath = join(home, "fake-data.json");
  process.env.FAKE_LINEAR_DATA = dataPath;
  delete process.env.FAKE_LINEAR_JSON;
  writeData({});
});
afterEach(() => { delete process.env.ADPC_MUSE_HOME; });

describe("audit prototypes", () => {
  it("P1 Rule B excludes Canceled", async () => {
    writeData({
      issues: [issue("NIN-30", "Canceled")],
      comments: { "NIN-30": [comment("c30", OTHER, "2026-12-13T00:00:00Z")] },
    });
    const cfg = makeConfig();
    const summary = await runCheck(cfg);
    expect(summary.ruleB.excluded).toEqual(["NIN-30"]);
    expect(summary.ruleB.queued).toEqual([]);
    expect(loadEvents(cfg).events).toHaveLength(0);
  });

  it("P2 acked comment does not re-queue on next poll (watermark)", async () => {
    writeData({
      issues: [issue("NIN-31", "InProgress")],
      comments: { "NIN-31": [comment("c31", OTHER, "2026-12-13T00:00:00Z")] },
    });
    const cfg = makeConfig();
    expect((await runCheck(cfg)).ruleB.queued).toEqual(["NIN-31"]);
    const file = loadEvents(cfg);
    file.events[0].status = "done";
    saveEvents(cfg, file);
    const again = await runCheck(cfg);
    expect(again.eventsQueued).toEqual([]);
    expect(loadEvents(cfg).events.filter((e) => e.status === "pending")).toHaveLength(0);
  });

  it("P3 backlogIssues follows pagination past 50", async () => {
    const issues = Array.from({ length: 51 }, (_, i) => issue(`NIN-${100 + i}`, "Backlog"));
    writeData({ issues });
    const all = await new LinearClient(makeConfig()).backlogIssues();
    expect(all).toHaveLength(51);
    expect(all.at(-1)?.identifier).toBe("NIN-150");
  });

  it("P4 latest comment is by createdAt, not array order", async () => {
    writeData({
      issues: [issue("NIN-32", "InProgress")],
      comments: { "NIN-32": [
        comment("c-new", OTHER, "2026-12-13T02:00:00Z"),
        comment("c-old", VIEWER.id, "2026-12-13T01:00:00Z"),
      ] },
    });
    const cfg = makeConfig();
    expect((await runCheck(cfg)).ruleB.queued).toEqual(["NIN-32"]);
    expect(loadEvents(cfg).events[0].comment?.id).toBe("c-new");
  });

  it("P5 config.json intervalSeconds takes effect", () => {
    const cfg = makeConfig({ intervalSeconds: 60 });
    expect(cfg.intervalSeconds).toBe(60);
    ensureInitialized(cfg);
    expect(watcherStatus(cfg).intervalSeconds).toBe(60);
  });

  it("P6 stale pid reports running=false pid=null", async () => {
    const cfg = makeConfig();
    ensureInitialized(cfg);
    const dead = spawn(process.execPath, ["-e", ""]);
    await new Promise((r) => dead.on("exit", r));
    saveWatcher(cfg, {
      pid: dead.pid!, createdAt: "2026-12-13T00:00:00Z", lastRunAt: null, nextRunAt: null,
      running: true, intervalSeconds: 300, version: "0.1.0",
      logFile: join(home, "logs", "watcher.log"), stateDir: join(home, "state"),
    });
    const status = watcherStatus(cfg);
    expect(status.running).toBe(false);
    expect(status.pid).toBeNull();
  });

  it("P7 stopWatcher does not kill a stranger pid", async () => {
    const cfg = makeConfig();
    ensureInitialized(cfg);
    const stranger = spawn(process.execPath, ["-e", "setTimeout(()=>{},30000)"]);
    try {
      saveWatcher(cfg, {
        pid: stranger.pid!, createdAt: "2026-12-13T00:00:00Z", lastRunAt: null, nextRunAt: null,
        running: true, intervalSeconds: 300, version: "0.1.0",
        logFile: join(home, "logs", "watcher.log"), stateDir: join(home, "state"),
      });
      const { stoppedPid } = await stopWatcher(cfg);
      expect(stoppedPid).toBeNull();
      expect(() => process.kill(stranger.pid!, 0)).not.toThrow();
    } finally {
      try { process.kill(stranger.pid!, "SIGKILL"); } catch { /* already dead */ }
    }
  });
});
