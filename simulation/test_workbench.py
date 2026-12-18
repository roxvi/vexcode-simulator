"""Exercise the shipped file offline, including its WebGL view and worker."""
from pathlib import Path
import argparse
import json

from playwright.sync_api import sync_playwright

HERE = Path(__file__).resolve().parent
FILE = HERE.parent / "Marble_Sorter_Simulator.html"


def exercise(page, screenshots=None):
    errors, network, checks = [], [], []
    page.on("pageerror", lambda e: errors.append(str(e)))
    page.on("console", lambda m: errors.append(m.text) if m.type == "error" else None)
    page.on("request", lambda req: network.append(req.url) if req.url.startswith(("https:", "http:")) else None)
    page.set_default_timeout(40000)
    page.goto(FILE.as_uri())
    page.wait_for_function("!document.querySelector('#run').disabled")
    field = lambda name: page.locator("#" + name)

    def check(label, condition):
        if not condition:
            raise AssertionError((label, field("status").inner_text(), errors))
        checks.append(label)

    def pause():
        if field("play").inner_text() == "Pause":
            field("play").click()

    def picture(name):
        if screenshots:
            screenshots.mkdir(exist_ok=True, parents=True)
            page.screenshot(path=screenshots / (name + ".png"), full_page=True)

    def layout(width):
        page.set_viewport_size({"width": width, "height": 930})
        check("fits " + str(width) + " px", page.evaluate("document.documentElement.scrollWidth <= innerWidth"))
        check("timeline " + str(width) + " px", field("timeline").bounding_box()["width"] > 45)
        check("canvas " + str(width) + " px", page.locator("#viewport canvas").bounding_box()["height"] > 200)

    def run(name, expected, material=None, inlet=None, fields=None, stage=None):
        field("test").select_option(name)
        if stage:
            field("station").select_option(stage)
        if material:
            field("material").select_option(material)
        if inlet:
            field("inlet").select_option(inlet)
        for key, value in (fields or {}).items():
            field(key).fill(str(value))
        field("run").click()
        page.wait_for_function("!document.querySelector('#run').classList.contains('cancel')", timeout=240000)
        pause()
        status = field("status").inner_text()
        check(name + " · " + status, expected in status)
        check("results · " + name, field("checkpoints").locator("tr").count() >= 1)
        print(name, status, flush=True)

    pause()
    check("all twelve events", field("batch-total").inner_text() == "12 / 12" and
          page.locator(".batch-ball").count() == 12 and page.locator("#checkpoints tr").count() == 12)
    layout(1400)
    field("results").click()
    check("embedded path map", "12.40 mm gap" in page.frame_locator("#map").locator("body").inner_text())
    with page.expect_download() as pending:
        field("download-report").click()
    check("embedded report", pending.value.path().read_bytes() == (HERE / "report.md").read_bytes())
    field("dismiss").click()
    check("close results", not field("summary").is_visible())
    field("rate").select_option(".15")
    page.locator(".batch-ball").first.click()
    pause()
    field("timeline").fill("25")
    check("steel skips LEDs", field("top-value").inner_text() == "—" and field("side-value").inner_text() == "—")
    check("steel confirmation", "Rear catch confirmed" in field("status").inner_text())
    picture("replay")
    field("next").click()
    pause()
    check("next marble", "clear bin" in field("status").inner_text())
    field("prev").click()
    pause()
    check("previous marble", field("prev").is_disabled())
    page.locator(".batch-ball").last.click()
    pause()
    check("last marble", field("next").is_disabled())
    field("timeline").fill("10000")
    check("final sensor samples", all(field(name + "-value").inner_text().endswith("%")
                                      for name in ("beam", "top", "side")))
    field("focus").click()
    check("bin close-up", field("focus").inner_text() == "Bin close-up" and "Teal tray" in field("legend-text").inner_text())
    picture("sorted")
    field("focus").click()
    # Stop within the same event turn. At 4x the first marble lasts under
    # 300 ms, less than a single software-rendered frame on a busy machine.
    page.evaluate("document.querySelector('#run').click(); document.querySelector('#play').click()")
    check("restart replay", field("rate").input_value() == "4" and "Marble 1 " in field("status").inner_text())
    field("cutaway").click()
    check("solid view", field("cutaway").get_attribute("aria-pressed") == "false")
    field("cutaway").click()
    run("flap", "Rear steel bin", "Steel", "flap")
    check("automatic close-up", field("focus").get_attribute("aria-pressed") == "true")
    field("timeline").fill("2300")
    picture("flap")
    run("flap", "supported this marble", "Wood")
    run("flap", "supported this marble", "Opaque")
    run("flap", "supported this marble", "Clear")
    run("flap", "Rear steel bin", "Clear", fields={"mass": 8.42})
    run("flap", "Steel stayed on the flap", "Steel", fields={"mass": 1.2})
    run("flap", "Rear steel bin", "Wood", "bare", {"mass": ""})
    check("no flap in STEP", field("flap-value").inner_text() == "—")
    run("flap", "Rear steel bin", "Steel", "guide")
    run("access", "Straight entry blocked")
    run("hand", "Measured bin · Wood", "Wood", "flap")
    for target, label in (("100", "Clear"), ("-100", "Opaque")):
        field("tray-setting").select_option(target)
        run("hand", "Measured bin · " + label, "Wood", "flap")
    field("tray-setting").select_option("original")
    run("hand", "Original plate", "Wood", "flap")
    check("four stages", field("checkpoints").locator("tr").count() == 4)
    field("checkpoints").get_by_role("button", name="Optical").click()
    check("jump to optical", field("stage").inner_text() == "Optical" and
          float(field("top-value").inner_text().rstrip("%")) > 10)
    picture("optical")
    run("station", "solid section", "Opaque", stage="drop")
    field("parameters").locator("details summary").click()
    field("lamp").uncheck()
    run("station", "Final location", "Wood", stage="beam")
    check("manual lamp off", field("light-detail").inner_text() == "Lamp off")
    field("lamp").check()
    field("parameters").locator("details summary").click()
    for i, target in enumerate(("Rear steel bin", "Middle-right exit", "Front-right exit")):
        field("test").select_option("hole")
        field("hole").select_option(str(i))
        run("hole", target)
    run("transfer", "Blocked")
    field("timeline").fill("10000")
    check("measured collision section", "12.40 mm" in field("legend-text").inner_text())
    picture("transfer")
    layout(390)
    picture("mobile-transfer")
    layout(1400)
    field("view").click()
    check("leave section", field("focus").get_attribute("aria-pressed") == "false")
    field("focus").click()
    check("return to section", "12.40 mm" in field("legend-text").inner_text())
    run("hopper1", "Blocked")
    field("test").select_option("hopper12")
    field("run").click()
    check("worker running", field("run").inner_text() == "Cancel test")
    field("run").click()
    check("cancel worker", "canceled" in field("status").inner_text())
    run("hopper12", "0 of 12 reached LOAD")
    picture("hopper")
    field("test").select_option("replay")
    pause()
    check("back to replay", field("replay-panel").is_visible())
    for width in (950, 760, 390, 360):
        layout(width)
    picture("mobile")
    check("no JavaScript errors", not errors)
    check("no external requests", not network)
    return checks


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--screenshots", type=Path)
    args = parser.parse_args()
    with sync_playwright() as w:
        browser = w.chromium.launch(headless=True, args=["--enable-unsafe-swiftshader", "--use-angle=metal"])
        page = browser.new_page(viewport={"width": 1400, "height": 930}, offline=True)
        try:
            checks = exercise(page, args.screenshots)
            result = {"engine": "Chromium " + browser.version, "offline": True, "passed": len(checks), "checks": checks}
            (HERE / "browser-results.json").write_text(json.dumps(result, indent=2, ensure_ascii=False) + "\n")
            print(len(checks), "browser assertions passed.")
        finally:
            browser.close()
