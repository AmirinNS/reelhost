// Watch page player: hls.js with a custom control bar, and the native <video>
// element on Safari. Poster, quality menu, sprite scrub preview and keyboard
// shortcuts follow design/reelhost-v1/DECISIONS.md.
(function () {
    "use strict";

    const player = document.getElementById("player");
    if (!player) {
        return;
    }
    const video = document.getElementById("video");
    const manifest = player.dataset.manifest;
    const spriteUrl = player.dataset.sprite;
    const vttUrl = player.dataset.vtt;
    const controls = document.getElementById("controls");
    const bigplay = document.getElementById("bigplay");
    const playButton = document.getElementById("play");
    const muteButton = document.getElementById("mute");
    const fullscreenButton = document.getElementById("fullscreen");
    const timeLabel = document.getElementById("time");
    const scrub = document.getElementById("scrub");
    const position = document.getElementById("position");
    const buffered = document.getElementById("buffered");
    const knob = document.getElementById("knob");
    const preview = scrub.querySelector(".preview");
    const previewTile = document.getElementById("preview-tile");
    const previewTime = document.getElementById("preview-time");
    const qualityButton = document.getElementById("quality");
    const qualityMenu = document.getElementById("quality-menu");

    let cues = [];
    let tileWidth = 160;
    let tileHeight = 90;
    let dragging = false;

    function clock(seconds) {
        if (!isFinite(seconds) || seconds < 0) {
            return "0:00";
        }
        const total = Math.round(seconds);
        const hours = Math.floor(total / 3600);
        const minutes = Math.floor((total % 3600) / 60);
        const secs = total % 60;
        const pad = (value) => String(value).padStart(2, "0");
        return hours ? hours + ":" + pad(minutes) + ":" + pad(secs) : minutes + ":" + pad(secs);
    }

    // ---------- Scrub preview from the sprite sheet ----------

    function parseTime(text) {
        const parts = text.trim().split(":").map(Number);
        return parts.length === 3
            ? parts[0] * 3600 + parts[1] * 60 + parts[2]
            : parts[0] * 60 + parts[1];
    }

    function parseCues(text) {
        const parsed = [];
        text.split(/\n\s*\n/).forEach((block) => {
            const lines = block.split("\n").map((line) => line.trim()).filter(Boolean);
            const timing = lines.findIndex((line) => line.indexOf("-->") > -1);
            if (timing < 0 || !lines[timing + 1]) {
                return;
            }
            const range = lines[timing].split("-->").map(parseTime);
            const fragment = lines[timing + 1].split("#")[1] || "";
            const geometry = new URLSearchParams(fragment).get("xywh");
            if (!geometry) {
                return;
            }
            const box = geometry.split(",").map(Number);
            parsed.push({ start: range[0], end: range[1], x: box[0], y: box[1], w: box[2], h: box[3] });
        });
        cues = parsed;
        if (cues.length) {
            tileWidth = cues[0].w || tileWidth;
            tileHeight = cues[0].h || tileHeight;
        }
    }

    function loadCues() {
        if (!vttUrl) {
            return;
        }
        fetch(vttUrl).then((response) => response.text()).then(parseCues).catch(() => {});
    }

    function showPreview(time) {
        if (!cues.length || !isFinite(video.duration)) {
            return;
        }
        const cue = cues.filter((item) => time >= item.start && time < item.end)[0] || cues[cues.length - 1];
        if (!cue) {
            return;
        }
        // The layout is derived from the tile positions, so the column count is
        // never hard-coded here.
        const columns = Math.max.apply(null, cues.map((item) => Math.round(item.x / tileWidth))) + 1;
        const rows = Math.ceil(cues.length / columns);
        previewTile.style.backgroundImage = 'url("' + spriteUrl + '")';
        previewTile.style.backgroundSize = columns * tileWidth + "px " + rows * tileHeight + "px";
        previewTile.style.backgroundPosition = "-" + cue.x + "px -" + cue.y + "px";
        previewTime.textContent = clock(time);
        preview.style.left = (time / video.duration) * 100 + "%";
    }

    // ---------- Seek bar ----------

    function render() {
        const duration = video.duration || 0;
        const time = video.currentTime || 0;
        const percent = duration ? (time / duration) * 100 : 0;
        position.style.width = percent + "%";
        knob.style.left = percent + "%";
        timeLabel.textContent = clock(time) + " / " + clock(duration);
        scrub.setAttribute("aria-valuemax", String(Math.round(duration)));
        scrub.setAttribute("aria-valuenow", String(Math.round(time)));
        scrub.setAttribute("aria-valuetext", clock(time) + " of " + clock(duration));
        let bufferedTo = 0;
        for (let index = 0; index < video.buffered.length; index += 1) {
            bufferedTo = Math.max(bufferedTo, video.buffered.end(index));
        }
        buffered.style.width = duration ? (bufferedTo / duration) * 100 + "%" : "0";
    }

    function seekTo(time) {
        if (!isFinite(video.duration)) {
            return;
        }
        video.currentTime = Math.min(video.duration, Math.max(0, time));
        render();
        showPreview(video.currentTime);
    }

    function timeAt(event) {
        const box = scrub.getBoundingClientRect();
        const ratio = Math.min(1, Math.max(0, (event.clientX - box.left) / box.width));
        return ratio * (video.duration || 0);
    }

    scrub.addEventListener("pointerdown", (event) => {
        dragging = true;
        scrub.classList.add("rh-dragging");
        scrub.setPointerCapture(event.pointerId);
        seekTo(timeAt(event));
    });
    scrub.addEventListener("pointermove", (event) => {
        showPreview(timeAt(event));
        if (dragging) {
            seekTo(timeAt(event));
        }
    });
    scrub.addEventListener("pointerup", (event) => {
        dragging = false;
        scrub.classList.remove("rh-dragging");
        if (scrub.hasPointerCapture(event.pointerId)) {
            scrub.releasePointerCapture(event.pointerId);
        }
    });
    scrub.addEventListener("pointercancel", () => {
        dragging = false;
        scrub.classList.remove("rh-dragging");
    });
    scrub.addEventListener("focus", () => showPreview(video.currentTime || 0));
    scrub.addEventListener("keydown", (event) => {
        const jumps = {
            ArrowLeft: () => seekTo(video.currentTime - 5),
            ArrowRight: () => seekTo(video.currentTime + 5),
            ArrowUp: () => seekTo(video.currentTime + 5),
            ArrowDown: () => seekTo(video.currentTime - 5),
            PageUp: () => seekTo(video.currentTime + 60),
            PageDown: () => seekTo(video.currentTime - 60),
            Home: () => seekTo(0),
            End: () => seekTo(video.duration),
        };
        const jump = jumps[event.key];
        if (!jump) {
            return;
        }
        event.preventDefault();
        jump();
    });

    // ---------- Playback ----------

    function syncPlayButton() {
        const playing = !video.paused && !video.ended;
        playButton.textContent = playing ? "\u23F8" : "\u25B6";
        playButton.setAttribute("aria-label", playing ? "Pause" : "Play");
        bigplay.hidden = playing || video.currentTime > 0;
    }

    function syncMuteButton() {
        const muted = video.muted || video.volume === 0;
        muteButton.textContent = muted ? "\u{1F507}" : "\u{1F508}";
        muteButton.setAttribute("aria-label", muted ? "Unmute" : "Mute");
    }

    function togglePlay() {
        if (video.paused) {
            const started = video.play();
            if (started) {
                started.catch(() => {});
            }
        } else {
            video.pause();
        }
    }

    function toggleFullscreen() {
        if (document.fullscreenElement) {
            document.exitFullscreen();
        } else if (player.requestFullscreen) {
            player.requestFullscreen();
        }
    }

    playButton.addEventListener("click", togglePlay);
    bigplay.addEventListener("click", togglePlay);
    video.addEventListener("click", togglePlay);
    muteButton.addEventListener("click", () => {
        video.muted = !video.muted;
    });
    fullscreenButton.addEventListener("click", toggleFullscreen);
    ["play", "pause", "ended", "timeupdate", "progress", "loadedmetadata", "durationchange"]
        .forEach((type) => video.addEventListener(type, () => {
            render();
            syncPlayButton();
        }));
    video.addEventListener("volumechange", syncMuteButton);
    syncMuteButton();

    // ---------- Quality menu ----------

    function buildQualityMenu(hls) {
        const levels = hls.levels
            .map((level, index) => ({ index, height: level.height, bitrate: level.bitrate }))
            .filter((level) => level.height)
            .sort((first, second) => second.height - first.height);
        const items = [];

        function addItem(label, level, height) {
            const button = document.createElement("button");
            button.type = "button";
            button.setAttribute("role", "menuitem");
            button.textContent = label;
            button.dataset.level = String(level);
            if (height) {
                button.dataset.height = String(height);
            }
            qualityMenu.appendChild(button);
            items.push(button);
            return button;
        }

        function currentHeight() {
            const level = hls.levels[hls.currentLevel];
            return level && level.height ? level.height + "p" : "Auto";
        }

        function label(button) {
            const level = Number(button.dataset.level);
            return level < 0 ? "Auto · " + currentHeight() : button.dataset.height + "p";
        }

        function closeMenu(returnFocus) {
            qualityMenu.classList.remove("rh-open");
            qualityButton.setAttribute("aria-expanded", "false");
            if (returnFocus) {
                qualityButton.focus();
            }
        }

        function openMenu(index) {
            qualityMenu.classList.add("rh-open");
            qualityButton.setAttribute("aria-expanded", "true");
            (items[index] || items[0]).focus();
        }

        const auto = addItem("Auto", -1);
        levels.forEach((level) => addItem(level.height + "p", level.index, level.height));
        auto.classList.add("rh-on");
        qualityButton.textContent = "Auto · " + (levels.length ? levels[0].height + "p" : "");

        function selectItem(chosen) {
            items.forEach((item) => item.classList.toggle("rh-on", item === chosen));
        }

        items.forEach((item) => item.addEventListener("click", () => {
            selectItem(item);
            hls.currentLevel = Number(item.dataset.level);
            qualityButton.textContent = label(item);
            closeMenu(true);
        }));

        qualityButton.addEventListener("click", () => {
            if (qualityMenu.classList.contains("rh-open")) {
                closeMenu(false);
            } else {
                openMenu(items.indexOf(document.querySelector(".rh-qmenu .rh-on")));
            }
        });
        qualityButton.addEventListener("keydown", (event) => {
            if (event.key === "ArrowDown" || event.key === "ArrowUp") {
                event.preventDefault();
                openMenu(event.key === "ArrowDown" ? 0 : items.length - 1);
            }
        });
        qualityMenu.addEventListener("keydown", (event) => {
            const current = items.indexOf(document.activeElement);
            if (event.key === "ArrowDown") {
                event.preventDefault();
                items[(current + 1) % items.length].focus();
            } else if (event.key === "ArrowUp") {
                event.preventDefault();
                items[(current - 1 + items.length) % items.length].focus();
            } else if (event.key === "Home") {
                event.preventDefault();
                items[0].focus();
            } else if (event.key === "End") {
                event.preventDefault();
                items[items.length - 1].focus();
            } else if (event.key === "Escape" || event.key === "Tab") {
                closeMenu(event.key === "Escape");
            }
        });
        document.addEventListener("click", (event) => {
            if (qualityMenu.classList.contains("rh-open")
                && !qualityMenu.contains(event.target)
                && event.target !== qualityButton) {
                closeMenu(false);
            }
        });

        hls.on(Hls.Events.LEVEL_SWITCHED, (event, data) => {
            const level = hls.levels[data.level];
            if (hls.currentLevel === -1) {
                qualityButton.textContent = "Auto · " + (level && level.height ? level.height + "p" : "");
            }
        });
    }

    // ---------- Keyboard shortcuts ----------

    document.addEventListener("keydown", (event) => {
        if (event.target.closest("#controls, input, textarea, select, button, a")) {
            return;
        }
        const duration = video.duration || 0;
        const jumps = {
            " ": () => togglePlay(),
            k: () => togglePlay(),
            j: () => seekTo(video.currentTime - 10),
            l: () => seekTo(video.currentTime + 10),
            ArrowLeft: () => seekTo(video.currentTime - 5),
            ArrowRight: () => seekTo(video.currentTime + 5),
            m: () => {
                video.muted = !video.muted;
            },
            f: () => toggleFullscreen(),
            Home: () => seekTo(0),
            End: () => seekTo(duration),
        };
        if (jumps[event.key]) {
            event.preventDefault();
            jumps[event.key]();
            return;
        }
        if (/^[0-9]$/.test(event.key) && isFinite(video.duration)) {
            seekTo(video.duration * (Number(event.key) / 10));
        }
    });

    // ---------- Start playback ----------

    function showStopped() {
        controls.hidden = true;
        bigplay.hidden = true;
        const box = document.createElement("div");
        box.className = "notready";
        box.innerHTML = '<div><p class="mb-2"><span class="st st-failed">Playback stopped</span></p>'
            + '<p class="text-muted-rh" style="font-size:14px">The stream could not be loaded.'
            + " The link may have expired, or the video is still being prepared.</p></div>";
        player.appendChild(box);
    }

    if (window.Hls && Hls.isSupported()) {
        const hls = new Hls({ enableWorker: true });
        hls.loadSource(manifest);
        hls.attachMedia(video);
        hls.on(Hls.Events.MANIFEST_PARSED, () => {
            buildQualityMenu(hls);
            controls.hidden = false;
            render();
        });
        hls.on(Hls.Events.ERROR, (event, data) => {
            if (data.fatal) {
                showStopped();
            }
        });
    } else if (video.canPlayType("application/vnd.apple.mpegurl")) {
        // Safari plays HLS natively; the quality menu has nothing to switch.
        video.src = manifest;
        controls.hidden = false;
        qualityButton.disabled = true;
        qualityButton.textContent = "Auto";
        qualityButton.title = "Safari chooses the quality";
    } else {
        showStopped();
    }

    loadCues();
}());
