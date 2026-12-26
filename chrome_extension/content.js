// On-demand LinkedIn Jobs DOM reader — invoked ONLY when the user clicks Capture in the popup.
// Zero timers, zero auto-scrolling, zero auto-clicking.

function extractJobId(url) {
  if (!url) return "";
  const m = url.match(/\/jobs\/view\/(?:[^/?#]*-)?(\d+)/i) || url.match(/currentJobId=(\d+)/i);
  return m ? m[1] : "";
}

function cleanText(el) {
  return (el && el.innerText ? el.innerText : "").replace(/\s+/g, " ").trim();
}

function extractOpenJob() {
  const url = window.location.href;
  let jobId = extractJobId(url);

  // Fallback: check active selected card in left list
  if (!jobId) {
    const activeCard = document.querySelector(
      ".jobs-search-results-list__list-item--active [data-job-id], .job-card-container--clickable.jobs-search-results-list__list-item--active"
    );
    if (activeCard) {
      jobId = activeCard.getAttribute("data-job-id") || activeCard.getAttribute("data-occludable-job-id") || "";
    }
  }

  const titleEl =
    document.querySelector(".job-details-jobs-unified-top-card__job-title h1") ||
    document.querySelector(".job-details-jobs-unified-top-card__job-title") ||
    document.querySelector("h1.t-24") ||
    document.querySelector("main h1");

  const companyEl =
    document.querySelector(".job-details-jobs-unified-top-card__company-name a") ||
    document.querySelector(".job-details-jobs-unified-top-card__company-name") ||
    document.querySelector(".jobs-unified-top-card__company-name");

  const metaEl =
    document.querySelector(".job-details-jobs-unified-top-card__primary-description-container") ||
    document.querySelector(".job-details-jobs-unified-top-card__tertiary-description-container") ||
    document.querySelector(".jobs-unified-top-card__bullet");

  const descEl =
    document.querySelector("#job-details") ||
    document.querySelector(".jobs-description__content") ||
    document.querySelector(".jobs-box__html-content");

  const title = cleanText(titleEl);
  const company = cleanText(companyEl) || "LinkedIn Employer";
  const rawMeta = cleanText(metaEl);
  const location = rawMeta.split("·")[0].trim() || "Bangladesh";
  const description = (descEl && descEl.innerText ? descEl.innerText : "").trim().slice(0, 7000);

  if (!title) return [];

  const canonicalUrl = jobId ? `https://www.linkedin.com/jobs/view/${jobId}/` : url;
  return [
    {
      title,
      company,
      location,
      source_url: canonicalUrl,
      description,
    },
  ];
}

function extractVisibleList() {
  const results = [];
  const seen = new Set();

  const anchors = document.querySelectorAll('a[href*="/jobs/view/"]');
  for (const a of anchors) {
    const href = a.href || a.getAttribute("href") || "";
    const jobId = extractJobId(href);
    if (!jobId || seen.has(jobId)) continue;

    // Prefer dedicated title span inside card links (avoids duplicated screen-reader text)
    const strongTitle = a.querySelector("strong") || a.querySelector("span[aria-hidden='true']") || a;
    const title = cleanText(strongTitle);
    if (!title || title.length < 3) continue;

    const card =
      a.closest("li") ||
      a.closest("[data-job-id]") ||
      a.closest(".job-card-container") ||
      a.closest(".entity-result") ||
      a.parentElement;

    let company = "LinkedIn Employer";
    let location = "Bangladesh";
    if (card) {
      const compEl =
        card.querySelector(".artdeco-entity-lockup__subtitle") ||
        card.querySelector(".job-card-container__primary-description") ||
        card.querySelector(".entity-result__primary-subtitle");
      const locEl =
        card.querySelector(".artdeco-entity-lockup__caption") ||
        card.querySelector(".job-card-container__metadata-item") ||
        card.querySelector(".entity-result__secondary-subtitle");

      if (compEl) company = cleanText(compEl) || company;
      if (locEl) location = cleanText(locEl) || location;
    }

    seen.add(jobId);
    results.push({
      title,
      company,
      location,
      source_url: `https://www.linkedin.com/jobs/view/${jobId}/`,
      description: "",
    });
  }

  // Also include the currently open job's full description if it matches one of the list items
  const openItems = extractOpenJob();
  if (openItems.length === 1) {
    const open = openItems[0];
    const match = results.find((r) => r.source_url === open.source_url);
    if (match && open.description) {
      match.description = open.description;
    } else if (!match && open.title) {
      results.unshift(open);
    }
  }

  return results;
}

window.__hireOpsCapture = (mode) => {
  if (mode === "current") return extractOpenJob();
  return extractVisibleList();
};
