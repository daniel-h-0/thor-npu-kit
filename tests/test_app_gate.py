# SPDX-License-Identifier: GPL-3.0-or-later
"""The app off the Thor: it asks the root service for nothing and starts nothing unless AYN's maker and model
say this is an AYN Thor. These read the source: the app's own behaviour on a phone needs a phone. Never contacts a device."""
import re
import subprocess
import tempfile
import unittest
from pathlib import Path

from test_menu_safe import sh

R = Path(__file__).resolve().parents[1]
APP = R / "app" / "java" / "thornpu" / "app"


def body(text, signature):
    """The body of the method whose declaration contains `signature`, braces matched."""
    at = text.index(signature)
    start = text.index("{", at)
    depth = 0
    for i in range(start, len(text)):
        depth += {"{": 1, "}": -1}.get(text[i], 0)
        if depth == 0:
            return text[start + 1:i]
    raise ValueError(signature)


def first_statement(text, signature):
    return body(text, signature).strip().split("\n", 1)[0].strip()


def joined(java):
    """Java source with the string literals that are added up across lines read as one."""
    return re.sub(r'"\s*\+\s*"', "", java)


def one_line(java):
    return " ".join(java.split())


@unittest.skipUnless(sh(), "POSIX shell required")
class DemoScript(unittest.TestCase):
    """app/assets/demo.sh as app/build.ps1 packs it (scripts/identity.sh pasted in for @IDENTITY@): off the Thor its one line, before it
    deletes, copies or starts anything."""

    def run_demo(self, maker, model):
        text = (R / "app" / "assets" / "demo.sh").read_text(encoding="utf-8")
        self.assertEqual(text.count("@IDENTITY@"), 1)
        text = text.replace("@IDENTITY@", (R / "scripts" / "identity.sh").read_text(encoding="utf-8").rstrip("\n"))
        fakes = f"""getprop() {{ case "$1" in ro.product.manufacturer) echo '{maker}' ;; ro.product.model) echo '{model}' ;; esac; }}
for c in pidof rm mktemp cp chmod setsid head; do eval "$c() {{ echo $c >> called; }}"; done
"""
        with tempfile.TemporaryDirectory() as d:
            # ($0 a demo.sh in a folder that does not exist, so that on a Thor it stops at its first step)
            r = subprocess.run([sh(), "-c", fakes + text, d + "/gone/demo.sh", "1000"], cwd=d, text=True, capture_output=True, timeout=15)
            return r, sorted(p.name for p in Path(d).iterdir())

    def test_demo_does_nothing_off_the_thor(self):
        for maker, model in [("samsung", "SM-S911B"), ("AYN", "AYN Odin2"), ("AYN", "Odin 2 Portal"), ("", ""), ("ayn", "AYN Thor"), ("ayn", "Odin2 Portal")]:
            with self.subTest(maker=maker, model=model):
                r, left = self.run_demo(maker, model)
                self.assertEqual((r.returncode, r.stdout), (1, "demo.sh: not an AYN Thor or Odin2 Portal: nothing was done\n"), r)
                self.assertEqual(left, [], "something ran before the identity check")

    def test_demo_passes_the_identity_on_a_thor(self):
        # the control: on supported AYN handhelds it goes on to its own first stop
        for model in ("AYN Thor", "Odin2 Portal"):
            with self.subTest(model=model):
                r, _ = self.run_demo("AYN", model)
                self.assertEqual((r.returncode, r.stdout), (1, "demo.sh: no folder\n"), r)


class Versions(unittest.TestCase):
    def test_the_report_reader_knows_the_checks_version(self):
        # a new VERSION in the check with an old reader would read every report as "Older version", with every fixture still green
        version = re.search(r"^VERSION=(\d+)$", (R / "scripts" / "thor-npu-check.in.sh").read_text(encoding="utf-8"), re.M).group(1)
        self.assertIn(f'l.get(0).equals("Thor NPU check {version}")', (APP / "Report.java").read_text(encoding="utf-8"))

    def test_the_app_waits_past_the_helpers_own_limit(self):
        # the helper gives up on a stalled NPU call after CALL_S and says why: the app's wait must be longer, or that sentence never arrives
        call_s = int(re.search(r"CALL_S = (\d+)", (R / "demo" / "serve.c").read_text(encoding="utf-8")).group(1))
        call_ms = int(re.search(r"CALL_MS = ([\d_]+);", (APP / "DemoSession.java").read_text(encoding="utf-8")).group(1).replace("_", ""))
        self.assertGreater(call_ms, call_s * 1000)


class AppGate(unittest.TestCase):
    def setUp(self):
        self.root = (APP / "Root.java").read_text(encoding="utf-8")
        self.main = (APP / "MainActivity.java").read_text(encoding="utf-8")

    def test_one_identity_for_scripts_and_app(self):
        sh = (R / "scripts" / "identity.sh").read_text(encoding="utf-8")
        maker, model_thor, model_portal = re.search(
            r'is_thor\(\) \{ \[ "\$1" = (\S+) \] && \{ \[ "\$2" = "([^"]+)" \] \|\| \[ "\$2" = "([^"]+)" \]; \}; \}', sh
        ).groups()
        java = (APP / "Device.java").read_text(encoding="utf-8")
        self.assertIn(f'MAKER = "{maker}"', java)
        self.assertIn(f'MODEL = "{model_thor}"', java)
        self.assertIn(f'ODIN2_PORTAL = "{model_portal}"', java)
        self.assertIn("return MAKER.equals(maker) && (MODEL.equals(model) || ODIN2_PORTAL.equals(model));", java)
        self.assertIn("return Device.isThor(Build.MANUFACTURER, Build.MODEL);", body(self.root, "static boolean onThor()"))

    def test_the_root_service_is_gated_in_one_place(self):
        self.assertEqual(first_statement(self.root, "static String run(String command)"), "if (!onThor()) {")
        self.assertEqual(first_statement(self.root, "static synchronized IBinder service()"), "if (!onThor()) {")
        # nothing else in the app reaches the service
        for f in APP.glob("*.java"):
            if f.name == "Root.java":
                continue
            text = f.read_text(encoding="utf-8")
            with self.subTest(file=f.name):
                self.assertNotIn("PServerBinder\"", text)
                self.assertNotIn(".transact(", text)
                self.assertNotIn("ServiceManager", text)

    def test_the_activity_starts_nothing_off_the_thor(self):
        self.assertIn("private final boolean thor = Root.onThor();", self.main)
        for signature in ("public String blocked(int kind)", "private void readStatus()", "public void saveScripts()", "public String qnnBlocked()"):
            with self.subTest(method=signature):
                self.assertEqual(first_statement(self.main, signature), "if (!thor) {")
        steps = body(self.main, "private void renderSteps()")
        self.assertIn("boolean ok = thor && rootOk() && running == null && !demoOn && !deviceBusy;", steps)
        self.assertIn("fallback.setVisibility(thor && statusRead && !rootOk()", steps)
        # every step button needs `ok` (and so the Thor), switch-on through `checked`
        self.assertIn("check.button.setEnabled(ok);", steps)
        self.assertIn("boolean checked = ok && ", steps)
        self.assertIn("on.button.setEnabled(checked && ", steps)
        self.assertIn("test.button.setEnabled(ok && ", steps)
        self.assertEqual(self.main.count("new SettingsView("), self.main.count(", thor);"))

    def test_permissions_and_https_submission_guards(self):
        manifest = (R / "app" / "AndroidManifest.xml").read_text(encoding="utf-8")
        perms = re.findall(r'<uses-permission\s+android:name="([^"]+)"', manifest)
        self.assertEqual(perms, ["android.permission.INTERNET", "android.permission.RECEIVE_BOOT_COMPLETED"])
        self.assertIn('android:usesCleartextTraffic="false"', manifest)
        client = (APP / "SubmitClient.java").read_text(encoding="utf-8")
        self.assertIn('t.startsWith("https://")', client)
        self.assertIn('throw new IOException("Refusing non-HTTPS URL")', client)
        build = (R / "app" / "build.ps1").read_text(encoding="utf-8")
        for name in perms:
            self.assertIn("uses-permission: name='" + name + "'", build)
        self.assertIn("Compare-Object $allowed", build)

    def test_optional_startup_uses_the_existing_guarded_steps(self):
        manifest = (R / "app" / "AndroidManifest.xml").read_text(encoding="utf-8")
        self.assertIn('android:name=".BootReceiver" android:exported="false"', manifest)
        self.assertIn('android:permission="android.permission.BIND_JOB_SERVICE"', manifest)
        self.assertNotIn("LOCKED_BOOT_COMPLETED", manifest)
        receiver = (APP / "BootReceiver.java").read_text(encoding="utf-8")
        job = (APP / "BootJob.java").read_text(encoding="utf-8")
        for gate in ("!Root.onThor()", "isSystemUser()", "enabled("):
            self.assertIn(gate, receiver)
            self.assertIn(gate, job)
        self.assertNotIn("Root.run(", receiver + job)
        self.assertNotIn("setPersisted(", receiver)
        self.assertLess(job.index("p.edit().clear().putString(NOTE, problem).commit()"), job.index("BootPolicy.run("))
        self.assertIn("work.checkedForBoot(id)", job)
        self.assertIn("jobFinished(params, false)", job)

    def test_the_startup_switch_unlocks_as_before(self):
        # the line under a locked switch names what unlocks it (BootPolicy.lockedHint); what unlocks it stays one place, unchanged
        self.assertEqual(one_line(body(self.main, "private boolean canAutomate()")),
                         "if (!thor || !rootOk() || BootJob.busy || running != null || demoOn || deviceBusy "
                         "|| !getSystemService(android.os.UserManager.class).isSystemUser()) return false; return startConfirmed();")
        self.assertEqual(one_line(body(self.main, "private boolean startConfirmed()")),
                         'String[] start = work.started("on"); '
                         'return start != null && BootPolicy.confirmed(status, start[0], Work.exitCode(work.log("on")));')
        settings = body(self.main, "private void renderSettings()")
        self.assertIn("ready = canAutomate();", settings)
        self.assertIn("settings.setAutomatic(enabled, !BootJob.busy && (enabled || ready),", settings)
        self.assertIn("startConfirmed(), startupWaits());", settings)
        # each thing at work that locks the switch has its sentence
        waits = body(self.main, "private String startupWaits()")
        for busy in ("if (running != null) {", "if (demoOn) {", "if (deviceBusy) {"):
            self.assertIn(busy, waits)

    def test_switch_on_says_where_the_start_after_a_restart_is_set(self):
        # by the tab's name: "Settings" alone could be read as Thor settings, which this card names too
        self.assertIn('"Starts the NPU until the next restart. Startup, in the Settings tab, can repeat it after a restart."', self.main)
        self.assertNotIn("Settings > Startup", self.main)
        self.assertIn("on.setNote(npuOn() ? onNote() : ", body(self.main, "private void renderSteps()"))
        # only for an NPU the kit's own module started: one that something else starts is left to that
        self.assertEqual(first_statement(self.main, "private String onNote()"), 'if (!"loaded".equals(status.get("module"))) {')
        self.assertIn("BootJob.enabled(this) ? ", body(self.main, "private String onNote()"))


class DemoPages(unittest.TestCase):
    """The two demo tabs say what they are: a user took their Start for the switch that turns frame generation on in games, and the stop on
    leaving the tab for a fault. These read the source, as the tests above do."""

    def setUp(self):
        self.page = (APP / "DemoPage.java").read_text(encoding="utf-8")
        self.main = (APP / "MainActivity.java").read_text(encoding="utf-8")

    def test_each_page_says_that_it_is_a_demo(self):
        self.assertIn('kind == DemoLink.FG ? "Frame generation demo" : "Neural upscaling demo"', self.page)
        self.assertIn('"This demo runs only while this tab is open and changes nothing in your games."', self.page)
        shown = joined(body(self.page, "void render()"))
        self.assertIn('start.setText(on ? "Stop demo" : "Start demo");', shown)
        # the empty stage, for either kind: where a game gets the feature, and that the demo switches nothing on there
        for games in ("In your games, frame generation comes from the app that runs them, if that app supports the NPU.",
                      "In your games, NPU upscaling comes from the app that runs them, if that app supports it."):
            self.assertIn(games + " This demo switches nothing on there.", shown)

    def test_a_demo_the_app_stopped_says_what_for(self):
        self.assertEqual(body(self.main, "private void showTabs()").count("Page.stop(DemoPage.LEFT_TAB);"), 2)
        self.assertEqual(body(self.main, "private void stopDemos()").count("Page.stop(DemoPage.LEFT_APP);"), 2)
        self.assertEqual(self.main.count("Page.stop("), 4)   # (no stop of the activity's without its reason)
        # a page with no demo running keeps what it shows: the activity stops both pages at every change of tab
        self.assertEqual(first_statement(self.page, "void stop(String why)"), "if (session == null) {")
        # with both screens every return to the app builds new pages: the reason goes to them, and a demo that the rebuild itself stops is told
        upper = body(self.main, "private void upperPage()")
        for p in ("fg", "up"):
            self.assertLess(upper.index(p + "Page.handOver()"), upper.index(p + "Page = new DemoPage("))
            self.assertLess(upper.index(p + "Page = new DemoPage("), upper.index(p + "Page.told(" + p + "Left);"))
        self.assertIn("return session != null ? LEFT_LAYOUT : left;", body(self.page, "String handOver()"))
        # the next start clears it first
        self.assertEqual(first_statement(self.page, "private void begin()"), "left = null;")
        # said on the stage, which is in sight wherever the column beside it is scrolled to; the sentence says what the stop did, not what
        # state the NPU is in now, and a reason why no start is possible now comes before it
        shown = body(self.page, "void render()")
        self.assertIn('String first = left != null ? "Stopped when " + left + ". Only the demo stopped: the NPU was left on."', shown)
        self.assertIn('placeholder.setText(why != null ? why : first + "\\n\\n" + (', shown)


if __name__ == "__main__":
    unittest.main()
