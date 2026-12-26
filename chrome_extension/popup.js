const connPill = document.getElementById("connPill");
const btnCurrent = document.getElementById("btnCurrent");
const btnList = document.getElementById("btnList");
const statusBox = document.getElementById("statusBox");

function showStatus(msg, tone = "ok") {
  statusBox.textContent = msg;
  statusBox.className = `status show ${tone}`;
}

chrome.runtime.sendMessage({ type: "HEALTH_CHECK" }, (res) => {
  if (res && res.ok) {
    connPill.textContent = "LOCAL OK";
    connPill.className = "pill ok";
  } else {
    connPill.textContent = "OFFLINE";
    connPill.className = "pill err";
    showStatus("HireOps is not running. Start .\\scripts\\start_app.ps1 first.", "err");
  }
});

async function runCapture(mode) {
  btnCurrent.disabled = true;
  btnList.disabled = true;
  showStatus("Reading visible LinkedIn jobs...", "ok");

  try {
    const [tab] = await chrome.tabs.query({ active: true, currentWindow: true });
    if (!tab || !tab.id || !tab.url || !tab.url.includes("linkedin.com")) {
      showStatus("Open a LinkedIn Jobs page (linkedin.com/jobs/...) first.", "err");
      return;
    }

    await chrome.scripting.executeScript({
      target: { tabId: tab.id },
      files: ["content.js"],
    });

    const [{ result: jobs }] = await chrome.scripting.executeScript({
      target: { tabId: tab.id },
      func: (m) => (window.__hireOpsCapture ? window.__hireOpsCapture(m) : []),
      args: [mode],
    });

    if (!jobs || jobs.length === 0) {
      showStatus("No LinkedIn jobs detected on this view. Open a job card or jobs list and try again.", "err");
      return;
    }

    chrome.runtime.sendMessage({ type: "SEND_JOBS", jobs }, (res) => {
      if (res && res.ok) {
        const d = res.data;
        showStatus(
          `Imported +${d.inserted_new} new job(s), enriched ${d.enriched_existing}, skipped ${d.skipped_duplicates} duplicate(s).`,
          "ok"
        );
      } else {
        showStatus(`Failed to send to HireOps: ${(res && res.error) || "Unknown error"}`, "err");
      }
    });
  } catch (err) {
    showStatus(`Capture error: ${String(err)}`, "err");
  } finally {
    btnCurrent.disabled = false;
    btnList.disabled = false;
  }
}

btnCurrent.addEventListener("click", () => runCapture("current"));
btnList.addEventListener("click", () => runCapture("list"));
