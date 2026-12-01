// Vanilla JS. No framework. Keep it small. Every block guards on the element it
// needs, so one file serves the library, the Uploads page and the watch page.

function csrfToken() {
    const meta = document.querySelector('meta[name="csrf-token"]');
    return meta ? meta.content : "";
}

// Post one file with progress. Returns the request so a caller can abort it.
function uploadFile(url, formData, onProgress) {
    const request = new XMLHttpRequest();
    request.open("POST", url);
    request.setRequestHeader("X-Requested-With", "XMLHttpRequest");
    request.upload.addEventListener("progress", (event) => {
        if (event.lengthComputable) {
            onProgress(event.loaded / event.total);
        }
    });
    const done = new Promise((resolve, reject) => {
        request.addEventListener("load", () => {
            let data = {};
            try {
                data = JSON.parse(request.responseText);
            } catch (error) {
                data = {};
            }
            if (request.status >= 200 && request.status < 300 && data.ok) {
                resolve(data);
            } else {
                reject(new Error(data.error || "The upload failed. Try again."));
            }
        });
        request.addEventListener("error", () => reject(new Error("The upload failed. Check your connection.")));
        request.addEventListener("abort", () => reject(new Error("cancelled")));
    });
    request.send(formData);
    return { done, abort: () => request.abort() };
}

function formDataFor(file, title, tags = "") {
    const data = new FormData();
    data.append("file", file, file.name);
    data.append("title", title || "");
    data.append("tags", tags);
    data.append("csrf_token", csrfToken());
    return data;
}

function selectOnly(buttons, chosen) {
    buttons.forEach((button) => {
        const on = button === chosen;
        button.classList.toggle("rh-on", on);
        button.setAttribute("aria-pressed", String(on));
    });
}

function wireDropZone(drop, input, onFiles) {
    ["dragover", "dragenter"].forEach((type) => drop.addEventListener(type, (event) => {
        event.preventDefault();
        drop.classList.add("over");
    }));
    ["dragleave", "dragend"].forEach((type) => drop.addEventListener(type, () => drop.classList.remove("over")));
    drop.addEventListener("drop", (event) => {
        event.preventDefault();
        drop.classList.remove("over");
        onFiles(Array.prototype.slice.call(event.dataTransfer.files || []));
    });
    drop.addEventListener("click", () => input.click());
    input.addEventListener("change", () => {
        onFiles(Array.prototype.slice.call(input.files));
        input.value = "";
    });
}

function initViewToggle() {
    const grid = document.getElementById("library-grid");
    const list = document.getElementById("library-list");
    if (!grid || !list) {
        return;
    }
    const buttons = Array.prototype.slice.call(document.querySelectorAll("[data-view]"));
    buttons.forEach((button) => button.addEventListener("click", () => {
        selectOnly(buttons, button);
        const showGrid = button.dataset.view === "grid";
        grid.hidden = !showGrid;
        list.hidden = showGrid;
    }));
}

function initDeleteModal() {
    const modal = document.getElementById("delete-modal");
    if (!modal) {
        return;
    }
    const name = document.getElementById("delete-modal-name");
    const form = document.getElementById("delete-modal-form");
    document.querySelectorAll("[data-delete]").forEach((button) => button.addEventListener("click", () => {
        name.textContent = button.dataset.deleteTitle || "";
        form.action = button.dataset.deleteUrl || "";
        bootstrap.Modal.getOrCreateInstance(modal).show();
    }));
}

function initCopyButtons() {
    document.querySelectorAll("[data-copy]").forEach((button) => button.addEventListener("click", () => {
        const source = document.getElementById(button.dataset.copy);
        if (!source) {
            return;
        }
        const text = source.value || source.textContent;
        const done = () => {
            const original = button.textContent;
            button.textContent = "Copied";
            setTimeout(() => {
                button.textContent = original;
            }, 2000);
        };
        if (navigator.clipboard) {
            navigator.clipboard.writeText(text).then(done, () => {
                button.textContent = "Press Ctrl+C";
            });
        } else {
            button.textContent = "Press Ctrl+C";
        }
    }));
}

function initShareModal() {
    const modal = document.getElementById("share-modal");
    if (!modal) {
        return;
    }
    const link = document.getElementById("share-link");
    const until = document.getElementById("share-until");
    const choices = document.getElementById("expiry-choice");

    if (choices) {
        const buttons = Array.prototype.slice.call(choices.querySelectorAll("button"));
        const show = (button) => {
            link.textContent = button.dataset.url;
            until.textContent = button.dataset.until;
        };
        const current = buttons.filter((button) => button.classList.contains("rh-on"))[0] || buttons[0];
        show(current);
        buttons.forEach((button) => button.addEventListener("click", () => {
            selectOnly(buttons, button);
            show(button);
        }));
    }

    // Share opens the Link tab, Embed would open the Embed tab.
    modal.addEventListener("show.bs.modal", (event) => {
        const wanted = event.relatedTarget && event.relatedTarget.dataset.tab === "embed"
            ? "tab-embed"
            : "tab-link";
        bootstrap.Tab.getOrCreateInstance(document.getElementById(wanted)).show();
    });
}

function initEmbedSettings() {
    const form = document.getElementById("embed-domain-form");
    if (!form) {
        return;
    }
    const input = document.getElementById("embed-domain");
    const list = document.getElementById("embed-domains");
    const status = document.getElementById("embed-domain-status");

    function show(domains) {
        list.textContent = "";
        domains.forEach((domain) => {
            const chip = document.createElement("span");
            chip.className = "domain";
            chip.appendChild(document.createTextNode(domain));
            const remove = document.createElement("button");
            remove.type = "button";
            remove.dataset.removeDomain = domain;
            remove.setAttribute("aria-label", "Remove " + domain);
            remove.textContent = "✕";
            chip.appendChild(remove);
            list.appendChild(chip);
        });
    }

    function save(domain, remove) {
        status.textContent = "Saving…";
        const data = new FormData(form);
        data.set("domain", domain);
        data.set("action", remove ? "remove" : "add");
        fetch(form.action, {
            method: "POST",
            body: data,
            headers: { "X-Requested-With": "XMLHttpRequest" },
        }).then((response) => response.json()).then((data) => {
            if (!data.ok) {
                status.textContent = data.error || "Could not save. Try again.";
                return;
            }
            show(data.embed_domains);
            input.value = "";
            status.textContent = "Allowed sites saved.";
        }).catch(() => {
            status.textContent = "Could not save. Try again.";
        });
    }

    form.addEventListener("submit", (event) => {
        event.preventDefault();
        if (input.value.trim()) {
            save(input.value.trim(), false);
        }
    });
    list.addEventListener("click", (event) => {
        const button = event.target.closest("[data-remove-domain]");
        if (button) {
            save(button.dataset.removeDomain, true);
        }
    });

    const code = document.getElementById("embed-code");
    const size = document.getElementById("embed-size");
    if (code && size) {
        const base = code.dataset.baseUrl;
        function updateCode() {
            const value = size.value;
            if (value === "responsive") {
                code.value = '<div style="position:relative;padding-top:56.25%">'
                    + '<iframe src="' + base + '" title="Video player"'
                    + ' style="position:absolute;inset:0;width:100%;height:100%;border:0"'
                    + ' allow="fullscreen" allowfullscreen></iframe></div>';
            } else {
                const dimensions = value.split("x");
                code.value = '<iframe src="' + base + '" width="' + dimensions[0]
                    + '" height="' + dimensions[1] + '" title="Video player"'
                    + ' allow="fullscreen" allowfullscreen></iframe>';
            }
        }
        size.addEventListener("change", updateCode);
        updateCode();
    }
}

function initPrivacyForm() {
    const form = document.getElementById("privacy-form");
    if (!form) {
        return;
    }
    const status = document.getElementById("privacy-status");
    const label = document.querySelector("[data-privacy-label]");
    form.addEventListener("change", () => {
        status.textContent = "Saving…";
        fetch(form.action, {
            method: "POST",
            body: new FormData(form),
            headers: { "X-Requested-With": "XMLHttpRequest" },
        })
            .then((response) => response.json())
            .then((data) => {
                if (!data.ok) {
                    status.textContent = data.error || "Could not save. Try again.";
                    return;
                }
                status.textContent = "Saved. This video is now " + data.privacy + ".";
                if (label) {
                    label.textContent = data.privacy.charAt(0).toUpperCase() + data.privacy.slice(1);
                }
            })
            .catch(() => {
                status.textContent = "Could not save. Try again.";
            });
    });
}

function initQuickUpload() {
    const modal = document.getElementById("quick-upload");
    const drop = document.getElementById("quick-drop");
    if (!modal || !drop) {
        return;
    }
    const input = document.getElementById("quick-file");
    const title = document.getElementById("quick-title");
    const tags = document.getElementById("quick-tags");
    const pick = document.getElementById("quick-pick");
    const progress = document.getElementById("quick-progress");
    const errorPanel = document.getElementById("quick-error");
    const errorText = document.getElementById("quick-error-text");
    const done = document.getElementById("quick-done");
    const foot = document.getElementById("quick-foot");
    const confirmPanel = document.getElementById("quick-confirm");
    const openPanel = document.getElementById("quick-open");
    const openLink = document.getElementById("quick-open-link");
    const filename = document.getElementById("quick-filename");
    const statusText = document.getElementById("quick-status");
    const bar = document.getElementById("quick-bar");
    const keep = document.getElementById("quick-keep");
    const stop = document.getElementById("quick-stop");
    const url = drop.dataset.uploadUrl;
    let active = null;

    function showBody(panel) {
        [pick, progress, errorPanel, done].forEach((element) => {
            element.hidden = element !== panel;
        });
        foot.hidden = panel === done;
        confirmPanel.hidden = true;
        openPanel.hidden = panel !== done;
    }

    function start(file) {
        filename.textContent = file.name;
        showBody(progress);
        active = uploadFile(url, formDataFor(file, title.value, tags.value), (fraction) => {
            const percent = Math.round(fraction * 100);
            bar.style.width = percent + "%";
            statusText.textContent = "Uploading " + percent + "%";
        });
        active.done.then((result) => {
            active = null;
            bar.style.width = "100%";
            statusText.textContent = "Uploaded";
            openLink.href = result.watch_url;
            showBody(done);
        }).catch((error) => {
            active = null;
            if (error.message === "cancelled") {
                return;
            }
            errorText.textContent = error.message;
            showBody(errorPanel);
        });
    }

    wireDropZone(drop, input, (files) => {
        if (files.length) {
            start(files[0]);
        }
    });

    // Closing mid-upload asks first instead of silently dropping the file.
    modal.addEventListener("hide.bs.modal", (event) => {
        if (active && confirmPanel.hidden) {
            event.preventDefault();
            confirmPanel.hidden = false;
            foot.hidden = true;
            keep.focus();
        }
    });
    keep.addEventListener("click", () => {
        confirmPanel.hidden = true;
        foot.hidden = false;
    });
    stop.addEventListener("click", () => {
        if (active) {
            active.abort();
        }
        active = null;
        bootstrap.Modal.getOrCreateInstance(modal).hide();
    });
    modal.addEventListener("hidden.bs.modal", () => {
        if (active) {
            active.abort();
        }
        active = null;
        title.value = "";
        bar.style.width = "0%";
        statusText.textContent = "Uploading 0%";
        showBody(pick);
    });
}

function initUploadsPage() {
    const drop = document.getElementById("drop-zone");
    const input = document.getElementById("file-input");
    const list = document.getElementById("upload-rows");
    if (!drop || !input || !list) {
        return;
    }
    const url = drop.dataset.uploadUrl;
    const pending = [];
    let sending = false;

    function addRow(file) {
        const row = document.createElement("div");
        row.className = "uprow";
        row.innerHTML =
            '<div><b></b><label class="visually-hidden">Tags</label>' +
            '<input class="form-control form-control-sm uprow-tags mb-1" maxlength="200" placeholder="Tags, comma separated">' +
            '<small class="tnum">Waiting</small></div>' +
            '<div class="pbar2"><i></i></div>' +
            '<div class="d-flex gap-2 align-items-center justify-content-end">' +
            '<span class="st st-uploaded">Uploaded</span></div>';
        row.querySelector("b").textContent = file.name;
        list.appendChild(row);
        const empty = document.getElementById("uploads-empty");
        if (empty) {
            empty.remove();
        }
        return row;
    }

    async function send(file, row) {
        const note = row.querySelector("small");
        const bar = row.querySelector(".pbar2 i");
        const pill = row.querySelector(".st");
        try {
            const tags = row.querySelector(".uprow-tags");
            const job = uploadFile(url, formDataFor(file, "", tags.value), (fraction) => {
                const percent = Math.round(fraction * 100);
                bar.style.width = percent + "%";
                note.textContent = "Uploading " + percent + "%";
            });
            const result = await job.done;
            bar.style.width = "100%";
            bar.classList.add("done");
            pill.className = "st st-queued";
            pill.textContent = "Queued";
            note.textContent = "Saved. Transcoding runs in the background; reload to see progress.";
            tags.disabled = true;
            const open = document.createElement("a");
            open.className = "btn btn-sm btn-ghost";
            open.href = result.watch_url;
            open.textContent = "Open";
            row.lastElementChild.appendChild(open);
        } catch (error) {
            bar.style.width = "100%";
            bar.classList.add("bad");
            pill.className = "st st-failed";
            pill.textContent = "Rejected";
            note.textContent = error.message;
        }
    }

    async function pump() {
        if (sending) {
            return;
        }
        sending = true;
        while (pending.length) {
            const item = pending.shift();
            await send(item.file, item.row);
        }
        sending = false;
    }

    wireDropZone(drop, input, (files) => {
        files.forEach((file) => {
            pending.push({ file, row: addRow(file) });
        });
        pump();
    });
}

document.addEventListener("DOMContentLoaded", () => {
    initViewToggle();
    initDeleteModal();
    initCopyButtons();
    initShareModal();
    initEmbedSettings();
    initPrivacyForm();
    initQuickUpload();
    initUploadsPage();
});
