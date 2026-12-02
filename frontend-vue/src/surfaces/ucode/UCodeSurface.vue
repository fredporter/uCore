<template>
  <div
    class="surface gridcore-surface"
    :class="[
      gridcorePresetClass,
      { 'surface--tab-nav-vertical': shell.tabOrientation === 'vertical' },
    ]"
  >
    <!-- Tab navigation: Terminal | Teletext | Pixel | Grid | Layer -->
    <SurfaceTabNav
      v-model="activeTab"
      :tabs="UCODE_TABS"
      :orientation="shell.tabOrientation"
      @toggle-orientation="shell.toggleTabOrientation()"
    >
      <template #actions v-if="activeTab!=='tools'">
        <span class="ucode-actions-spacer"></span>
        <button
          class="surface-tab-nav__action-btn"
          title="Reload"
          aria-label="Reload current uCode view"
          @click="reloadGrid"
        >
          <UIcon name="refresh" />
        </button>
        <button
          class="surface-tab-nav__action-btn"
          title="Save"
          aria-label="Save current uCode document"
          @click="exportGrid"
        >
          <UIcon name="save" />
        </button>
        <button
          class="surface-tab-nav__action-btn"
          title="Load"
          aria-label="Load a uCode document"
          @click="triggerImport"
        >
          <UIcon name="folder_open" />
        </button>
        <button
          class="surface-tab-nav__action-btn preset-toggle"
          title="Viewport presets"
          aria-label="Viewport presets"
          :aria-expanded="showPresets"
          @click="showPresets = !showPresets"
        >
          <UIcon name="dashboard" />
        </button>
      </template>
    </SurfaceTabNav>

    <!-- ─── Layer tab: full layer surface (shared canvas) ─── -->

    <!-- ─── Pixel Editor tab: true sub-cell 24×24 colour bitmap editor ─── -->
    <BananaStudio v-if="activeTab === 'tools'" scope="grid" class="gridcore-tools" />
    <div v-else-if="activeTab === 'pixel'" class="pixel-editor-layout">
      <div class="pixel-editor-body editor-prose-layout">
        <div class="pixel-editor-main">
          <EditorProseHeading title="Pixel Editor" :measurements="[pixelLatticeMeasurement, `${pixelCell.w}×${pixelCell.h} bitmap px`]" />
          <div v-if="teletextHandoff" class="pixel-editor-handoff" role="status">
            <span class="pixel-editor-handoff__note">{{ teletextHandoffNote }}</span>
            <button type="button" class="usx-btn usx-btn--sm" @click="returnTeletextDraft">
              <UIcon name="undo" aria-hidden="true" /> Return to review
            </button>
            <button type="button" class="usx-btn usx-btn--sm" @click="teletextHandoff = null">Dismiss</button>
          </div>
          <!-- Editing controls belong in the shared sidebar, never above the viewport. -->
          <div v-if="false" class="pixel-toolbar" aria-hidden="true">
            <div class="pixel-toolbar__dims">
              <span class="pixel-toolbar__label"
                >{{ pixelCell.w }}×{{ pixelCell.h }}</span
              >
            </div>
            <div class="pixel-toolbar__tools">
              <button
                v-for="t in PIXEL_TOOLS"
                :key="t.id"
                class="pixel-tool-btn"
                :class="{ active: pixelTool === t.id }"
                :title="t.label"
                @click="pixelTool = t.id"
              >
                <UIcon :name="t.icon" />
              </button>
            </div>
            <div class="pixel-toolbar__actions">
              <button
                class="pixel-toolbar__action-btn"
                title="Fill all pixels with current colour"
                @click="fillPixelEditor"
              >
                Fill
              </button>
              <button
                class="pixel-toolbar__action-btn"
                title="Clear all pixels"
                @click="clearPixelEditor"
              >
                Clear
              </button>
              <button
                class="pixel-toolbar__action-btn"
                title="Undo"
                :disabled="!pixelCanUndo"
                @click="undoPixel"
              >
                Undo
              </button>
              <button
                class="pixel-toolbar__action-btn"
                title="Redo"
                :disabled="!pixelCanRedo"
                @click="redoPixel"
              >
                Redo
              </button>
              <button
                class="pixel-toolbar__action-btn"
                title="Export pixel data"
                @click="exportPixelData"
              >
                Export
              </button>
              <button class="pixel-toolbar__action-btn" :disabled="!pixelSelection" @click="copyPixelSelection">Copy</button>
              <button class="pixel-toolbar__action-btn" :disabled="!pixelSelection" @click="cutPixelSelection">Cut</button>
              <button class="pixel-toolbar__action-btn" :disabled="!pixelHasClipboard" @click="pastePixelSelection">Paste</button>
              <button class="pixel-toolbar__action-btn" :disabled="!pixelSelection" @click="flipPixelSelection(true)">Flip H</button>
              <button class="pixel-toolbar__action-btn" :disabled="!pixelSelection" @click="flipPixelSelection(false)">Flip V</button>
              <button class="pixel-toolbar__action-btn" :disabled="!pixelSelection" @click="rotatePixelSelection(true)">Rotate ↻</button>
              <button class="pixel-toolbar__action-btn" :disabled="!pixelSelection" @click="movePixelSelection(-1, 0)">←</button>
              <button class="pixel-toolbar__action-btn" :disabled="!pixelSelection" @click="movePixelSelection(1, 0)">→</button>
              <button class="pixel-toolbar__action-btn" :disabled="!pixelSelection" @click="movePixelSelection(0, -1)">↑</button>
              <button class="pixel-toolbar__action-btn" :disabled="!pixelSelection" @click="movePixelSelection(0, 1)">↓</button>
              <button class="pixel-toolbar__action-btn" @click="addPixelFrame">+ Frame</button>
              <button class="pixel-toolbar__action-btn" @click="duplicatePixelFrame">Duplicate</button>
              <button class="pixel-toolbar__action-btn" :disabled="pixelFrameCount <= 1" @click="deletePixelFrame">Delete</button>
              <button class="pixel-toolbar__action-btn" :class="{ active: pixelOnionSkin }" @click="pixelOnionSkin = !pixelOnionSkin; renderPixelBuffer()">Onion</button>
              <button class="pixel-toolbar__action-btn" :class="{ active: pixelPlaying }" @click="togglePixelPlayback">{{ pixelPlaying ? "Stop" : "Play" }}</button>
              <label class="layer-editor__info">
                {{ pixelFrameDuration }}ms
                <input type="range" min="16" max="1000" step="16" :value="pixelFrameDuration" @input="setPixelFrameDuration" />
              </label>
            </div>
            <div class="pixel-toolbar__actions">
              <button
                v-for="(_, index) in pixelFrames"
                :key="index"
                class="pixel-toolbar__action-btn"
                :class="{ active: pixelActiveFrame === index }"
                @click="selectPixelFrame(index)"
              >{{ index + 1 }}</button>
            </div>
            <span class="layer-editor__info">{{ pixelDirty ? "Modified" : "Saved" }}</span>
            <div class="pixel-toolbar__palette">
              <button
                class="pixel-tool-btn"
                :class="{ active: showColorPopover }"
                title="Colour Picker"
                @click="showColorPopover = !showColorPopover"
                @blur="hideColorPopover"
              >
                <UIcon name="palette" />
              </button>
              <!-- 32-colour popover -->
              <div
                class="pixel-colour-popover"
                v-if="showColorPopover"
                @mousedown.prevent
              >
                <button
                  v-for="(c, i) in PIXEL_PALETTE"
                  :key="i"
                  class="pixel-colour-popover__swatch"
                  :class="{ 'fg-active': pixelColor === i }"
                  :style="{ background: c.hex }"
                  :title="`${c.name} · ${i}`"
                  @click="pixelColor = i"
                >
                  <span v-if="pixelColor === i" class="colour-marker fg"
                    >●</span
                  >
                </button>
              </div>
            </div>
          </div>
          <div
            class="pixel-canvas-wrapper"
            ref="pixelCanvasRef"
            tabindex="0"
            role="region"
            aria-label="Pixel editor canvas"
            @keydown="onPixelKeydown"
            @pointerdown="pixelIsDragging = true"
            @pointerup="pixelIsDragging = false"
            @pointercancel="pixelIsDragging = false"
            @pointerleave="pixelIsDragging = false"
          >
            <span class="editor-section__label editor-section__label--overlay">
              {{ pixelSymbol || "?" }} · ink
              {{ pixelInk?.w ?? 0 }}×{{ pixelInk?.h ?? 0 }}
            </span>
          </div>
        </div>
        <!-- Sidebar: colours, font, symbol map, library -->
        <aside class="editor-sidebar">
          <div class="sidebar-section">
            <h4 class="sidebar-title">Tools</h4>
            <div class="sidebar-tool-grid">
              <button v-for="t in PIXEL_TOOLS" :key="t.id" class="pixel-tool-btn" :class="{ active: pixelTool === t.id }" :title="t.label" :aria-label="t.label" @click="pixelTool = t.id"><UIcon :name="t.icon" /></button>
            </div>
          </div>
          <div class="sidebar-section">
            <h4 class="sidebar-title">Actions</h4>
            <div class="sidebar-icon-actions">
              <button class="pixel-tool-btn" aria-label="Fill" title="Fill" @click="fillPixelEditor"><UIcon name="format_paint" aria-hidden="true" /></button>
              <button class="pixel-tool-btn" aria-label="Clear" title="Clear" @click="clearPixelEditor"><UIcon name="delete_sweep" aria-hidden="true" /></button>
              <button class="pixel-tool-btn" aria-label="Undo" title="Undo" :disabled="!pixelCanUndo" @click="undoPixel"><UIcon name="undo" aria-hidden="true" /></button>
              <button class="pixel-tool-btn" aria-label="Redo" title="Redo" :disabled="!pixelCanRedo" @click="redoPixel"><UIcon name="redo" aria-hidden="true" /></button>
              <button class="pixel-tool-btn" aria-label="Export" title="Export" @click="exportPixelData"><UIcon name="download" aria-hidden="true" /></button>
              <button class="pixel-tool-btn" aria-label="Import" title="Import" @click="triggerSymbolImport"><UIcon name="upload" aria-hidden="true" /></button>
            </div>
            <span class="sidebar-meta">{{ pixelDirty ? "Modified" : "Saved" }}</span>
          </div>
          <div v-if="pixelSelection || pixelHasClipboard" class="sidebar-section">
            <h4 class="sidebar-title">Selection</h4>
            <div class="sidebar-icon-actions">
              <button class="pixel-tool-btn" aria-label="Copy" title="Copy" :disabled="!pixelSelection" @click="copyPixelSelection"><UIcon name="content_copy" aria-hidden="true" /></button>
              <button class="pixel-tool-btn" aria-label="Cut" title="Cut" :disabled="!pixelSelection" @click="cutPixelSelection"><UIcon name="content_cut" aria-hidden="true" /></button>
              <button class="pixel-tool-btn" aria-label="Paste" title="Paste" :disabled="!pixelHasClipboard" @click="pastePixelSelection"><UIcon name="content_paste" aria-hidden="true" /></button>
              <button class="pixel-tool-btn" aria-label="Flip horizontally" title="Flip horizontally" :disabled="!pixelSelection" @click="flipPixelSelection(true)"><UIcon name="flip" aria-hidden="true" /></button>
              <button class="pixel-tool-btn" aria-label="Flip vertically" title="Flip vertically" :disabled="!pixelSelection" @click="flipPixelSelection(false)"><UIcon name="flip_camera_android" aria-hidden="true" /></button>
              <button class="pixel-tool-btn" aria-label="Rotate" title="Rotate" :disabled="!pixelSelection" @click="rotatePixelSelection(true)"><UIcon name="rotate_right" aria-hidden="true" /></button>
            </div>
            <div class="sidebar-tool-grid">
              <button class="pixel-tool-btn" :disabled="!pixelSelection" aria-label="Move left" @click="movePixelSelection(-1, 0)">←</button>
              <button class="pixel-tool-btn" :disabled="!pixelSelection" aria-label="Move up" @click="movePixelSelection(0, -1)">↑</button>
              <button class="pixel-tool-btn" :disabled="!pixelSelection" aria-label="Move down" @click="movePixelSelection(0, 1)">↓</button>
              <button class="pixel-tool-btn" :disabled="!pixelSelection" aria-label="Move right" @click="movePixelSelection(1, 0)">→</button>
            </div>
          </div>
          <div class="sidebar-section">
            <h4 class="sidebar-title">Animation</h4>
            <div class="sidebar-icon-actions">
              <button class="pixel-tool-btn" aria-label="Add frame" title="Add frame" @click="addPixelFrame"><UIcon name="add_box" aria-hidden="true" /></button>
              <button class="pixel-tool-btn" aria-label="Duplicate frame" title="Duplicate frame" @click="duplicatePixelFrame"><UIcon name="content_copy" aria-hidden="true" /></button>
              <button class="pixel-tool-btn" aria-label="Delete frame" title="Delete frame" :disabled="pixelFrameCount <= 1" @click="deletePixelFrame"><UIcon name="delete" aria-hidden="true" /></button>
              <button class="pixel-tool-btn" aria-label="Onion skin" title="Onion skin" :class="{ active: pixelOnionSkin }" @click="pixelOnionSkin = !pixelOnionSkin; renderPixelBuffer()"><UIcon name="layers" aria-hidden="true" /></button>
              <button class="pixel-tool-btn" :class="{ active: pixelPlaying }" :aria-label="pixelPlaying ? 'Stop' : 'Play'" :title="pixelPlaying ? 'Stop' : 'Play'" @click="togglePixelPlayback"><UIcon :name="pixelPlaying ? 'stop' : 'play_arrow'" aria-hidden="true" /></button>
            </div>
            <div class="sidebar-tool-grid sidebar-tool-grid--frames">
              <button v-for="(_, index) in pixelFrames" :key="index" class="pixel-tool-btn" :class="{ active: pixelActiveFrame === index }" @click="selectPixelFrame(index)">{{ index + 1 }}</button>
            </div>
            <label class="sidebar-range pixel-frame-timing"><span>{{ pixelFrameDuration }} ms</span><input type="range" aria-label="Frame duration" min="16" max="1000" step="16" :value="pixelFrameDuration" @input="setPixelFrameDuration" /></label>
          </div>
          <div class="sidebar-section">
            <h4 class="sidebar-title">Colours</h4>
            <div class="sidebar-chars-grid">
              <button
                v-for="(c, i) in PIXEL_PALETTE"
                :key="i"
                class="sidebar-char-chip sidebar-colour-swatch"
                :class="{ 'fg-active': pixelColor === i }"
                :style="{ background: c.hex }"
                :title="`${c.name} · ${i}`"
                @click="pixelColor = i"
              >
                <span v-if="pixelColor === i" class="colour-marker fg">●</span>
              </button>
            </div>
          </div>
          <div class="sidebar-section">
            <h4 class="sidebar-title">Symbol</h4>
            <div class="sidebar-char-row">
              <input
                class="sidebar-char-input"
                v-model="pixelSymbol"
                aria-label="Glyph or emoji grapheme"
              />
              <span class="sidebar-char-code">{{ pixelSymbolCode }}</span>
            </div>
            <div class="sidebar-font-btns">
              <button class="sidebar-font-btn" @click="() => loadGlyphFromFont()">
                Load
              </button>
              <button class="sidebar-font-btn" @click="saveGlyphToMap">
                Save
              </button>
            </div>
          </div>
          <div class="sidebar-section">
            <div class="sidebar-font-btns">
              <button class="sidebar-font-btn" @click="exportSymbolLibrary">Export library</button>
            </div>
          </div>
          <div class="sidebar-section sidebar-font-chars sidebar-section--glyphs">
            <h4 class="sidebar-title">Glyph library</h4>
            <input v-model="glyphSearch" class="asset-panel__search" type="search" placeholder="Search assets…" aria-label="Search Pixel glyph library" />
            <select v-model="glyphCategory" class="asset-panel__select" aria-label="Pixel asset category">
              <option value="all">All</option><option value="glyph">Glyphs</option><option value="symbol">Symbols</option><option value="icon">Icons</option><option value="emoji">Emoji</option><option value="teletext-mosaic">Mosaics</option><option value="sprite">Sprites</option><option value="bob">BOBs</option>
            </select>
            <div class="sidebar-chars-grid">
              <button
                v-for="item in glyphAllMatches"
                :key="item.id"
                class="sidebar-char-chip"
                :class="{ selected: pixelSymbol === item.preview }"
                :title="`${item.label} · ${item.rendering}`"
                @click="selectPixelSymbol(item.preview)"
              >
                <span v-if="item.bitmap" class="catalogue-bitmap" :style="{ gridTemplateColumns: `repeat(${item.bitmap.width}, 1fr)`, gridTemplateRows: `repeat(${item.bitmap.height}, 1fr)` }" aria-hidden="true">
                  <i v-for="(pixel, index) in item.bitmap.pixels" :key="index" :class="{ active: pixel }"></i>
                </span>
                <template v-else>{{ item.preview }}</template>
              </button>
            </div>
          </div>
          <input
            ref="symbolImportRef"
            type="file"
            accept=".json"
            class="ucode-import-input"
            @change="onSymbolImportFile"
          />
        </aside>
      </div>
    </div>

    <!-- ─── Curated Software Library ─── -->
    <div v-else-if="activeTab === 'library'" class="software-library-layout">
      <section class="software-library-main" aria-labelledby="software-library-title">
        <header class="software-library-header">
          <div class="software-library-heading">
            <UIcon name="local_library" aria-hidden="true" />
            <h2 id="software-library-title">uCode Software Library</h2>
          </div>
          <button class="usx-btn software-library-refresh" :disabled="softwareLibraryLoading" @click="loadSoftwareLibrary"><UIcon name="refresh" aria-hidden="true" />{{ softwareLibraryLoading ? "Loading…" : "Refresh" }}</button>
        </header>
        <p v-if="softwareLibraryError" class="software-library-message software-library-message--error">{{ softwareLibraryError }}</p>
        <p v-else-if="softwareLibraryLoading" class="software-library-message">Loading curated capsules…</p>
        <template v-else>
          <div class="software-library-filters" aria-label="Filter software library">
            <label><span>Search</span><input v-model="softwareLibrarySearch" type="search" placeholder="Title, platform or treatment" aria-label="Search software titles" /></label>
            <label><span>Status</span><select v-model="softwareLibraryStatus" aria-label="Filter by readiness"><option value="all">All</option><option value="launchable">Launchable</option><option value="verified">Verified</option><option value="configured">Configured</option><option value="research">Research</option></select></label>
            <span class="software-library-result-count">{{ filteredSoftwareTitles.length }} title{{ filteredSoftwareTitles.length === 1 ? "" : "s" }}</span>
          </div>
          <div class="matrix-grid" role="listbox" aria-label="Curated software titles">
          <button v-for="title in filteredSoftwareTitles" :key="title.id" class="usx-btn matrix-card software-title-card" :class="{ selected: selectedSoftwareTitle?.id === title.id }" role="option" :aria-selected="selectedSoftwareTitle?.id === title.id" @click="selectSoftwareTitle(title.id)">
            <span class="software-title-card__top">
              <UIcon name="terminal" aria-hidden="true" />
              <span class="software-title-card__status" :class="`software-title-card__status--${title.status}`">{{ title.status }}</span>
            </span>
            <strong>{{ title.title }}</strong>
            <span>{{ title.year }} · {{ title.platform }}</span>
            <p>{{ title.summary }}</p>
            <span class="software-title-card__meta">{{ title.treatment }} · {{ title.lensCoverage }}</span>
          </button>
          <p v-if="filteredSoftwareTitles.length === 0" class="software-library-message">No capsules match these filters.</p>
        </div>
        </template>
      </section>
      <aside ref="softwareDetails" class="editor-sidebar software-library-sidebar" tabindex="-1" aria-label="Selected software capsule">
        <template v-if="selectedSoftwareTitle">
          <div class="sidebar-section">
            <h3 class="software-library-sidebar__title">{{ selectedSoftwareTitle.title }}</h3>
            <span class="sidebar-meta">{{ selectedSoftwareTitle.platform }} · {{ selectedSoftwareTitle.year }}</span>
            <p v-if="!selectedSoftwareTitle.launchable" class="sidebar-help"><strong>{{ selectedSoftwareTitle.launchBlockedReason || "This capsule is unavailable for launch." }}</strong></p>
            <p class="sidebar-help">{{ selectedSoftwareTitle.summary }}</p>
          </div>
          <div class="sidebar-section">
            <h4 class="sidebar-title">Capsule</h4>
            <dl class="software-capsule-facts">
              <div><dt>Treatment</dt><dd>{{ selectedSoftwareTitle.treatment }}</dd></div>
              <div><dt>Runtime</dt><dd>{{ selectedSoftwareTitle.runtime }}</dd></div>
              <div><dt>Media</dt><dd>{{ selectedSoftwareTitle.mediaPolicy }}</dd></div>
              <div><dt>LENS</dt><dd>{{ selectedSoftwareTitle.lensCoverage }}</dd></div>
            </dl>
          </div>
          <div class="sidebar-section">
            <h4 class="sidebar-title">SKINs</h4>
            <div class="software-chip-row"><span v-for="skin in selectedSoftwareTitle.skins" :key="skin" class="software-chip">{{ skin }}</span></div>
          </div>
          <div class="sidebar-section">
            <h4 class="sidebar-title">Input</h4>
            <div class="software-chip-row"><span v-for="control in selectedSoftwareTitle.controls" :key="control" class="software-chip">{{ control }}</span></div>
          </div>
          <div v-if="softwareTitleDetailLoading" class="sidebar-section"><p class="sidebar-help">Loading title record…</p></div>
          <template v-else-if="softwareTitleDetail">
            <details v-if="softwareTitleDetail.source?.available" class="sidebar-section software-library-details">
              <summary>Source · {{ softwareTitleDetail.source.path }}</summary>
              <pre>{{ softwareSourcePreview }}</pre>
            </details>
            <details v-if="softwareTitleDetail.learning.length" class="sidebar-section software-library-details">
              <summary>Learning notes · {{ softwareTitleDetail.learning.length }}</summary>
              <article v-for="document in softwareTitleDetail.learning" :key="document.path"><strong>{{ document.path }}</strong><pre>{{ document.text }}</pre></article>
            </details>
            <details v-if="softwareTitleDetail.evidence" class="sidebar-section software-library-details">
              <summary>Compatibility evidence</summary>
              <dl class="software-capsule-facts">
                <div><dt>Edition</dt><dd>{{ softwareTitleDetail.evidence.edition }}</dd></div>
                <div><dt>Engine</dt><dd>{{ softwareTitleDetail.evidence.engine }}</dd></div>
                <div><dt>Licence</dt><dd>{{ softwareTitleDetail.evidence.licence }}</dd></div>
              </dl>
              <code class="software-evidence-hash">{{ softwareTitleDetail.evidence.entrySha256 }}</code>
            </details>
            <details v-if="softwareTitleDetail.media.policy === 'user-supplied'" open class="sidebar-section software-library-details software-media-guide">
              <summary>Media guide · {{ softwareTitleDetail.media.state }}</summary>
              <p>{{ softwareTitleDetail.media.licenceNotice }}</p>
              <ol><li>Choose an exact supported edition.</li><li>Verify its checksum locally.</li><li>Store the media inside its private capsule; uCode never redistributes it.</li></ol>
              <p>{{ softwareTitleDetail.media.nextStep }}</p>
              <span class="sidebar-meta">Accepted: {{ softwareTitleDetail.media.acceptedExtensions?.join(', ') || 'edition-specific' }}</span>
            </details>
          </template>
          <div class="sidebar-section software-library-launch">
            <div class="software-library-lifecycle">
              <button class="usx-btn" :disabled="softwareLifecycleLoading" @click="inspectSelectedCapsule('probe')">Probe</button>
              <button class="usx-btn" :disabled="softwareLifecycleLoading || !selectedSoftwareTitle.evidence" @click="inspectSelectedCapsule('verify')">Verify</button>
            </div>
            <button class="usx-btn usx-btn--primary" :disabled="!selectedSoftwareTitle.launchable || softwareLaunchLoading" @click="launchSelectedSoftware">{{ softwareLaunchLoading ? "Preparing…" : "Launch in Terminal" }}</button>
            <p v-if="softwareLifecycleMessage" class="sidebar-help" aria-live="polite">{{ softwareLifecycleMessage }}</p>
            <p v-if="softwareLaunchMessage" class="sidebar-help" aria-live="polite">{{ softwareLaunchMessage }}</p>
            <p v-if="!selectedSoftwareTitle.launchable && softwareTitleDetail?.media.policy !== 'user-supplied' && softwareTitleDetail?.media.nextStep" class="sidebar-help">{{ softwareTitleDetail.media.nextStep }}</p>
          </div>
        </template>
      </aside>
    </div>

    <!-- ─── Grid Builder tab: Layer Editor ─── -->
    <div v-else-if="activeTab === 'grid'" class="grid-editor-layout editor-prose-layout">
      <!-- Slide-in preset popover (floats over editor) -->
      <div class="preset-popover" :class="{ open: showPresets }">
        <div class="preset-popover__inner">
          <button
            v-for="(p, i) in VIEWPORT_PRESETS"
            :key="p.name"
            class="preset-popover__item"
            :class="{ active: viewportIndex === i }"
            @click="selectPreset(i)"
          >
            <span class="preset-popover__dims">{{ p.cols }}×{{ p.rows }}</span>
            <span class="preset-popover__desc">{{ p.description }}</span>
          </button>
        </div>
      </div>
      <div class="grid-editor-main">
        <EditorProseHeading title="Grid Editor" :measurements="gridMeasurements" />
        <!-- Layer Editor — full layer as primary editing surface -->
        <div class="layer-editor-primary">
          <div
            class="layer-editor__viewport"
            ref="layerViewportRef"
            tabindex="0"
            role="region"
            aria-label="Grid editor canvas"
            @keydown="onLayerKeydown"
            @pointerdown="onLayerPointerDown"
          ></div>
          <button type="button" class="usx-btn usx-btn--primary grid-import-btn" @click="triggerImport">
            <UIcon name="upload" aria-hidden="true" />
            Import grid
          </button>
          <input ref="importInputRef" type="file" accept=".json" hidden @change="onImportFile" />
        </div>
      </div>
      <aside class="editor-sidebar grid-editor-sidebar" aria-label="Grid Editor tools">
        <div class="grid-toolstrip">
          <div role="group" aria-label="Drawing tools">
            <button
              v-for="tool in GRID_PRIMARY_TOOLS"
              :key="tool.id"
              type="button"
              class="usx-btn pixel-tool-btn"
              :class="{ active: currentTool === tool.id }"
              :aria-pressed="currentTool === tool.id"
              :title="tool.label"
              :aria-label="tool.label"
              @click="currentTool = tool.id"
            ><UIcon :name="tool.icon" /></button>
          </div>
          <div role="group" aria-label="Edit actions">
            <button type="button" class="usx-btn pixel-tool-btn" aria-label="Undo" title="Undo" :disabled="!gridCanUndo" @click="undoGridEdit"><UIcon name="undo" /></button>
            <button type="button" class="usx-btn pixel-tool-btn" aria-label="Redo" title="Redo" :disabled="!gridCanRedo" @click="redoGridEdit"><UIcon name="redo" /></button>
            <button type="button" class="usx-btn pixel-tool-btn" aria-label="Clear grid" title="Clear grid" @click="clearLayer"><UIcon name="delete_sweep" /></button>
          </div>
        </div>
        <div class="grid-tool-options">
          <div role="group" aria-label="Grid size" class="layer-editor__dims grid-tool-size">
            <span class="sidebar-title">Size</span>
            <input class="layer-editor__input" type="number" v-model.number="layerCols" min="4" max="256" aria-label="Grid columns" @change="onLayerResize" />
            <span aria-hidden="true">×</span>
            <input class="layer-editor__input" type="number" v-model.number="layerRows" min="4" max="256" aria-label="Grid rows" @change="onLayerResize" />
          </div>
          <div class="grid-tool-option">
            <label for="grid-brush-size" class="sidebar-title">Footprint</label>
            <select id="grid-brush-size" v-model="gridBrushSize" class="asset-panel__select">
              <option value="auto">Auto ({{ automaticBrushFootprint.w }}×{{ automaticBrushFootprint.h }})</option>
              <option v-for="ratio in gridRatios" :key="ratio" :value="ratio">{{ ratio }}</option>
            </select>
          </div>
          <div class="grid-tool-option">
            <label for="gridline-spacing" class="sidebar-title">Gridlines</label>
            <select id="gridline-spacing" v-model="gridlineSpacing" class="asset-panel__select">
              <option value="off">Off</option>
              <option v-for="ratio in gridRatios" :key="ratio" :value="ratio">{{ ratio }}</option>
            </select>
          </div>
        </div>
        <div class="grid-brush-controls">
          <input
            class="sidebar-char-input"
            v-model="selectedChar"
            @input="selectedGridAssetId = undefined"
            :title="selectedCharCode"
            aria-label="Active brush grapheme"
          />
          <div class="sidebar-chars-grid" role="group" aria-label="Brush colours">
            <button v-for="(c, i) in PALETTE" :key="i" type="button" class="usx-btn sidebar-char-chip sidebar-colour-swatch" :class="{ 'fg-active': selectedFg === i, 'bg-active': selectedBg === i }" :style="{ background: c.hex }" :title="`${c.name} · click foreground · right-click background`" :aria-label="c.name" :aria-pressed="selectedFg === i" @click="selectedFg = i" @click.right.prevent="selectedBg = i"><span v-if="selectedBg === i" class="colour-marker bg">B</span></button>
          </div>
        </div>
        <span class="sidebar-meta">Cell ({{ layerCursorCol }}, {{ layerCursorRow }}) · Dot ({{ layerCursorCol * gridDotsW }}, {{ layerCursorRow * gridDotsH }}) · {{ gridDirty ? "Modified" : "Saved" }}</span>
        <div class="sidebar-section sidebar-font-chars sidebar-section--glyphs">
          <h4 class="sidebar-title">Glyph library</h4>
          <input v-model="glyphSearch" class="asset-panel__search" type="search" placeholder="Search glyphs" aria-label="Search glyphs" />
          <div class="asset-panel__row" role="group" aria-label="Glyph family">
            <button type="button" class="usx-btn layer-map-selector__btn" :class="{ active: gridFamily === 'all' }" :aria-pressed="gridFamily === 'all'" @click="gridFamily = 'all'">All</button>
            <button v-for="family in GLYPH_FAMILIES" :key="family" type="button" class="usx-btn layer-map-selector__btn" :class="{ active: gridFamily === family }" :aria-pressed="gridFamily === family" @click="gridFamily = family">{{ family }}</button>
          </div>
          <div class="sidebar-chars-grid">
            <button
              v-for="{ item, bitmap, square, badge } in gridGlyphMatches"
              :key="item.id"
              type="button"
              class="usx-btn sidebar-char-chip"
              :class="{ selected: selectedGridAssetId === item.id, 'grid-glyph-chip--square': square }"
              :title="`${item.label} · ${badge} sub-cells · ${item.family === 'terminal' ? 'Press Start 2P' : item.rendering}`"
              :aria-label="`${item.label} (${badge} sub-cells)`"
              :aria-pressed="selectedGridAssetId === item.id"
              @click="selectGridAsset(item)"
            >
              <span v-if="bitmap" class="catalogue-bitmap" :style="{ gridTemplateColumns: `repeat(${bitmap.width}, 1fr)`, gridTemplateRows: `repeat(${bitmap.height}, 1fr)` }" aria-hidden="true">
                <i v-for="(pixel, index) in bitmap.pixels" :key="index" :class="{ active: pixel }"></i>
              </span>
              <template v-else>{{ item.preview }}</template>
              <span class="sidebar-char-badge" aria-hidden="true">{{ badge }}</span>
            </button>
          </div>
        </div>
      </aside>
    </div>

    <!-- ─── Terminal / Teletext tabs ─── -->
    <template v-else>
      <div class="surface__body" :class="{ 'editor-prose-layout editor-prose-layout--glyphs': activeTab === 'glyphs', 'world-map-layout': activeTab === 'layer' }">
        <div class="preset-popover" :class="{ open: showPresets }">
          <div class="preset-popover__inner">
            <button
              v-for="(p, i) in VIEWPORT_PRESETS"
              :key="p.name"
              class="preset-popover__item"
              :class="{ active: viewportIndex === i }"
              :aria-pressed="viewportIndex === i"
              @click="selectPreset(i)"
            >
              <span class="preset-popover__dims"
                >{{ p.cols }}×{{ p.rows }}</span
              >
              <span class="preset-popover__desc">{{ p.description }}</span>
            </button>
          </div>
        </div>
        <aside v-if="activeTab === 'layer'" class="asset-panel asset-panel--layers" aria-label="World stack">
          <input ref="importInputRef" type="file" accept=".json" hidden @change="onImportFile" />
          <h3 class="asset-panel__title">World stack</h3>
          <div class="world-gridline-control">
            <label for="world-map" class="sidebar-title">Map</label>
            <select id="world-map" class="asset-panel__select" :value="worldNavigation.root" @change="selectWorldGrid(($event.target as HTMLSelectElement).value)">
              <option v-for="grid in worldNavigation.roots" :key="grid.address" :value="grid.address">{{ grid.name }}</option>
            </select>
            <button type="button" class="usx-btn usx-btn--sm" aria-label="Zoom out one map level" title="Zoom out one map level" :disabled="!worldNavigation.parent" @click="selectWorldGrid(worldNavigation.parent ?? activeWorldAddress)">
              <UIcon name="zoom_out" aria-hidden="true" />
            </button>
          </div>
          <div class="world-gridline-control">
            <label for="world-gridlines" class="sidebar-title">Gridlines</label>
            <select id="world-gridlines" class="asset-panel__select" v-model="worldGridlineSpacing">
              <option value="off">Off</option>
              <option v-for="ratio in gridRatios" :key="ratio" :value="ratio">{{ ratio }}</option>
            </select>
          </div>
          <div class="asset-panel__section world-layer-selector" role="group" aria-label="Select map layer">
            <button v-for="{ grid, number } in worldNavigation.rows" :key="grid.address" type="button" class="usx-btn layer-row" :class="{ active: activeWorldAddress === grid.address }" :aria-pressed="activeWorldAddress === grid.address" @click="selectWorldGrid(grid.address)">
              <span class="layer-row__state" aria-hidden="true">{{ number }}</span>
              <span class="layer-row__state">{{ grid.address.split('-')[0] }}</span>
              <span class="layer-row__name">{{ grid.name }}</span>
              <span class="layer-row__meta">{{ grid.address }}</span>
            </button>
          </div>
          <div class="asset-panel__row">
            <button class="layer-map-selector__btn" @click="addWorldChild">Add child</button>
            <button class="layer-map-selector__btn" :disabled="worldGrids.length <= 1" @click="deleteWorldGrid">Delete</button>
          </div>
          <button class="layer-map-selector__btn layer-map-selector__btn--primary" @click="editWorldGrid">Edit selected Grid</button>
          <span class="layer-map-selector__label">{{ activeWorldAddress }} · {{ WORLD_GRID_COLS }}×{{ WORLD_GRID_ROWS }}</span>
          <span class="layer-map-selector__label">{{ worldViewportMeasurement }}</span>
          <LayerLinksPanel
            :grids="worldLinkGrids"
            :links="worldStack.links"
            :active-address="activeWorldAddress"
            @update:links="applyWorldLinks"
          />
        </aside>
        <aside v-if="activeTab === 'glyphs'" class="asset-panel asset-panel--glyphs" aria-label="Glyph and asset library">
          <h3 class="asset-panel__title">Glyph library</h3>
          <input
            v-model="glyphSearch"
            class="asset-panel__search"
            type="search"
            placeholder="Search symbols…"
            aria-label="Search character catalogue"
          />
          <select v-model="glyphSet" class="asset-panel__select" aria-label="Glyph set">
            <option v-for="set in GLYPH_SETS" :key="set.id" :value="set.id">{{ set.label }}</option>
          </select>
          <span class="layer-map-selector__label">{{ inspectorGlyphMatches.length }} assets</span>
          <div class="asset-panel__catalogue-grid" role="listbox" aria-label="Character selection">
            <button v-for="item in inspectorGlyphMatches" :key="item.id" class="sidebar-char-chip" :title="item.label" @click="selectGlyphEntry(item)">
              <span v-if="item.bitmap" class="catalogue-bitmap" :style="{ gridTemplateColumns: `repeat(${item.bitmap.width}, 1fr)`, gridTemplateRows: `repeat(${item.bitmap.height}, 1fr)` }" aria-hidden="true">
                <i v-for="(pixel, index) in item.bitmap.pixels" :key="index" :class="{ active: pixel }"></i>
              </span>
              <template v-else>{{ item.preview }}</template>
            </button>
          </div>
          <span v-if="selectedGlyphEntry" class="layer-map-selector__label" :title="selectedGlyphEntry.grapheme?.id">{{ selectedGlyphEntry.label }}</span>
          <div class="asset-panel__row">
            <button v-if="selectedGlyphEntry" class="layer-map-selector__btn" @click="editSelectedGlyph">Edit Pixel</button>
            <button v-if="selectedGlyphEntry" class="layer-map-selector__btn" @click="sendSelectedGlyphToGrid">To Grid</button>
            <button v-if="selectedGlyphEntry" class="layer-map-selector__btn" @click="addSelectedGlyphToLayer">To Layer</button>
          </div>
          <div class="asset-panel__row">
            <button class="layer-map-selector__btn" @click="exportCharacterCatalogue">Export</button>
            <button class="layer-map-selector__btn" @click="glyphImportInput?.click()">Import</button>
          </div>
          <input ref="glyphImportInput" hidden type="file" accept="application/json,.json" @change="importCharacterCatalogue" />
          <span v-if="selectedGlyphEntry" class="layer-map-selector__label">{{ selectedGlyphEntry.rendering }} · {{ selectedGlyphEntry.provenance }}</span>
        </aside>
        <Teleport to="body">
        <div v-if="activeTab === 'teletext'" class="viewport-controls viewport-controls--teletext gridcore-ui" role="group" aria-label="Teletext controls">
          <RouterLink v-if="teletextShowControls && isSonicCataloguePage(teletextPage)" class="usx-btn" to="/sonic">
            <UIcon name="usb" aria-hidden="true" /> SonicScrewdriver
          </RouterLink>
          <button v-if="teletextShowControls && isSonicCataloguePage(teletextPage) && sonicCatalogueState === 'unavailable'"
            class="usx-btn" type="button" @click="loadSonicTeletextCatalogue">Retry catalogue</button>
          <button
            class="layer-map-selector__btn teletext-controls-toggle"
            type="button"
            aria-label="Controls"
            title="Teletext controls"
            :class="{ active: teletextShowControls }"
            :aria-expanded="teletextShowControls"
            @click="toggleTeletextControls"
          >
            <UIcon name="tune" aria-hidden="true" />
          </button>
          <button
            v-if="teletextShowControls"
            class="layer-map-selector__btn"
            :class="{ active: teletextMode === 'reader' }"
            @click="setTeletextMode('reader')"
          >
            Reader
          </button>
          <button
            v-if="teletextShowControls"
            class="layer-map-selector__btn"
            :class="{ active: teletextMode === 'graphics' }"
            @click="setTeletextMode('graphics')"
          >
            Graphics
          </button>
          <button
            v-if="teletextShowControls && teletextMode === 'reader'"
            class="layer-map-selector__btn"
            :class="{ active: teletextShowKeypad }"
            :aria-expanded="teletextShowKeypad"
            aria-controls="teletext-keypad"
            @click="teletextShowKeypad = !teletextShowKeypad"
          >
            Keypad
          </button>
          <div
            v-if="teletextMode === 'reader' && teletextShowKeypad"
            id="teletext-keypad"
            class="teletext-keypad"
            aria-label="Teletext page keypad"
          >
            <span class="teletext-keypad__display" aria-live="polite">
              {{ teletextReader.entry || `P${teletextPage}` }}
            </span>
            <button
              v-for="digit in ['1','2','3','4','5','6','7','8','9','0']"
              :key="digit"
              class="teletext-keypad__key"
              :aria-label="`Enter page digit ${digit}`"
              @click="enterTeletextKeypadDigit(digit)"
            >{{ digit }}</button>
            <button class="teletext-keypad__key teletext-keypad__key--wide" @click="teletextGoBack">Back</button>
          </div>
          <template v-if="teletextShowControls && teletextMode === 'graphics'">
            <div class="teletext-graphics-controls" aria-label="Teletext graphics tools">
              <section class="teletext-control-group">
                <span class="teletext-control-group__title">Tool</span>
                <div class="teletext-control-group__grid">
                  <button v-for="tool in TELETEXT_GRAPHICS_TOOLS" :key="tool" class="layer-map-selector__btn" :class="{ active: teletextGraphicsTool === tool }" @click="teletextGraphicsTool = tool">{{ tool }}</button>
                </div>
              </section>
              <section class="teletext-control-group">
                <span class="teletext-control-group__title">Ink</span>
                <div class="teletext-colour-grid">
                  <button v-for="colour in [1, 2, 3, 4, 5, 6, 7]" :key="`teletext-colour-${colour}`" class="teletext-colour-key" :class="{ active: teletextGraphicsColour === colour }" :style="{ background: PALETTE[colour]?.hex }" :aria-label="`Teletext colour ${PALETTE[colour]?.name || colour}`" @click="teletextGraphicsColour = colour"></button>
                </div>
              </section>
              <section class="teletext-control-group">
                <span class="teletext-control-group__title">Edit</span>
                <div class="teletext-control-group__grid teletext-control-group__grid--actions">
                  <button class="layer-map-selector__btn" :disabled="!teletextGraphicsCanUndo" @click="undoTeletextGraphic">Undo</button>
                  <button class="layer-map-selector__btn" :disabled="!teletextGraphicsCanRedo" @click="redoTeletextGraphic">Redo</button>
                  <button class="layer-map-selector__btn" @click="clearTeletextGraphic">Clear</button>
                  <button class="layer-map-selector__btn" @click="triggerTeletextImageImport">Image</button>
                  <button class="layer-map-selector__btn" :disabled="!teletextGraphicsSelection" @click="copyTeletextGraphicSelection">Copy</button>
                  <button class="layer-map-selector__btn" :disabled="!teletextGraphicsSelection" @click="cutTeletextGraphicSelection">Cut</button>
                  <button class="layer-map-selector__btn" :disabled="!teletextGraphicsSelection" @click="saveTeletextGraphicStamp">Save stamp</button>
                </div>
              </section>
              <section class="teletext-control-group teletext-control-group--stamps">
                <span class="teletext-control-group__title">Stamps</span>
                <div class="teletext-control-group__grid">
                  <button v-for="stamp in teletextNamedStamps" :key="stamp.id" class="layer-map-selector__btn" :class="{ active: teletextSelectedStampId === stamp.id }" @click="selectTeletextGraphicStamp(stamp.id)">{{ stamp.label }}</button>
                </div>
              </section>
            </div>
            <TeletextGenerationMatrix :returned="teletextDraft" @handoff="openTeletextHandoff" />
            <input
              ref="teletextImageInput"
              type="file"
              accept="image/*"
              hidden
              @change="importTeletextImage"
            />
          </template>
        </div>
        </Teleport>
        <div v-if="activeTab === 'terminal'" class="terminal-commands-bar">
          <span class="terminal-commands-bar__title">uCode Commands</span>
          <span class="terminal-commands-bar__meta" :data-prompt-state="terminalPromptState" :data-prompt-generation="terminalPromptGeneration">{{ terminalCommandsMeta }}</span>
          <button
            v-if="terminalMode === 'capsule'"
            class="terminal-commands-bar__return"
            type="button"
            @click="returnToInterpreter"
          >
            Return to uCode Commands
          </button>
          <span class="terminal-commands-bar__depot" :class="`is-${depotState}`" :title="depotStatusDetail">{{ depotStatusLabel }}</span>
        </div>
        <div class="surface__canvas" :class="{ 'surface__canvas--teletext': activeTab === 'teletext' }">
          <EditorProseHeading v-if="activeTab === 'glyphs'" title="Glyphs" :measurements="[squareCellMeasurement, `${inspectorGlyphMatches.length} assets`]" />
          <textarea
            v-if="activeTab === 'terminal'"
            ref="terminalInputCapture"
            class="terminal-input-capture"
            aria-label="uCode Commands"
            autocapitalize="off"
            autocomplete="off"
            autocorrect="off"
            spellcheck="false"
            @compositionstart="terminalComposing = true"
            @compositionend="onTerminalCompositionEnd"
            @input="onTerminalTextInput"
            @keydown="onTerminalKeydown"
          ></textarea>
          <div
            ref="gridContainer"
            class="ucode-viewport"
            :class="{ 'ucode-viewport--terminal': activeTab === 'terminal', 'ucode-viewport--teletext': activeTab === 'teletext' }"
            role="region"
            tabindex="0"
            :aria-label="`${currentTitle} viewport`"
            @keydown="onSharedKeydown"
            @mousedown="focusGridContainer"
            @pointerdown="onSharedPointerStart"
            @pointermove="onSharedPointerMove"
            @pointerup="onSharedPointerActivate"
          >
            <div v-if="activeTab === 'glyphs'" ref="glyphCanvasFrame" class="glyph-canvas-frame"
              :style="{ aspectRatio: `${glyphInspectorColumns} / ${glyphInspectorRows}` }"></div>
          </div>
          <button
            v-if="activeTab === 'layer' && australiaLocator"
            type="button"
            class="usx-btn australia-locator"
            aria-label="Return to Australia overview"
            title="Return to Australia overview"
            @click="selectWorldGrid(AUSTRALIA_OVERVIEW_ADDRESS)"
          >
            <span ref="australiaLocatorHost" class="australia-locator__map" aria-hidden="true"></span>
            <span>Australia</span>
          </button>
        </div>
      </div>
    </template>
  </div>
</template>

<script setup lang="ts">
import EditorProseHeading from "./EditorProseHeading.vue";
import BananaStudio from "../browserui/panels/BananaStudio.vue";
import "../../recipes/components/cardMatrix.css";
/**
 * @component UCodeSurface
 * @description uCode bridge surface — unified hub with Pixel Editor, Grid Builder, and Layer Composer.
 * All modes use the framework-agnostic <gridui-canvas> Web Component.
 * @category surfaces
 * @usage Routed at '/ucode'.
 */
import { ref, computed, watch, onMounted, onUnmounted, nextTick } from "vue";
import { useRoute, useRouter } from "vue-router";
import { NMS_INDEX_PAGE, nmsReferenceDetail, nmsReferenceIndex } from "@/grid-core/teletext/nms-reference";
import { UCORE_API } from "../../api/base";
import { useShellStore } from "../../stores/shell";
import { useGridCoreSettingsStore } from "../../stores/gridcoreSettings";
import SurfaceTabNav from "../../skills/molecules/SurfaceTabNav.vue";
import type { TabDef } from "../../skills/molecules/SurfaceTabNav.vue";
import TeletextGenerationMatrix from "./TeletextGenerationMatrix.vue";
import UIcon from "../../skills/atoms/UIcon.vue";
import LayerLinksPanel from "./LayerLinksPanel.vue";
import {
  describeHandoff,
  dominantColour,
  draftFromEdit,
  maskFromPixels,
  maskToPixels,
  type HandoffDraft,
  type TeletextHandoff,
} from "./teletextHandoff";
import {
  bedsteadGlyphRenderer,
  createGridUICanvas,
  terminalGlyphRenderer,
  type GridUICanvasElement,
  type GlyphPreview,
} from "../../grid-core/gridui-canvas";
import {
  createBuffer,
  writeString,
  fill,
  scroll as scrollBuffer,
  cloneBuffer,
  clear as clearBuffer,
} from "../../grid-core/buffer";
import { scaleBuffer, GRID_PRESETS, DEFAULT_GRID_EDITOR_COLS, DEFAULT_GRID_EDITOR_ROWS } from "../../grid-core/algebra";
import { intersectingStamps, stampBuffer, type GridStampCell } from "../../grid-core/stamp";
import { PALETTE_DARK, PALETTE_PIXEL_32 } from "@udos/gridcore/palette";
import { GridEditor } from "@udos/gridcore/editor";
import {
  BASELINE_LAYER_NAMES,
  deserializeLayerProject,
  LayerComposer,
  serializeLayerProject,
  type BlendMode,
  type ComposedLayer,
  type EdgeLink,
  type LayerProjectDocument,
} from "@udos/gridcore/layers";
import type { BitmapGlyphRenderer } from "../../grid-core/g0-renderer";
import { rasterizeMosaic } from "../../grid-core/mosaic-bitmap";
import type { GridBuffer, GridCell } from "@udos/gridcore/buffer/cell";
import {
  CHARACTER_CATALOGUE,
  GLYPH_FAMILIES,
  collectionBadge,
  deserializeCharacterCatalogue,
  glyphCollection,
  searchCharacterCatalogue,
  serializeCharacterCatalogue,
  type CharacterCatalogueCategory,
  type CharacterCatalogueEntry,
  type GlyphFamily,
} from "@udos/gridcore/characters";
import {
  actionFromKey,
  actionFromPoint,
  actionFromSwipe,
  hitTestGridRegions,
  moveGridRegionFocus,
  type GridActionEvent,
  type GridRegion,
} from "@udos/gridcore/interaction";
import {
  dotsToPx,
  registerDotsH,
  registerDotsW,
  SQUARE_CELL,
  TALL_CELL,
} from "@udos/gridcore/coordinates/dot";
import {
  HOST_COMMAND_HELP,
  createSonicCommandHandler,
  parseHostCommand,
  type HostCommand,
  type SonicBridge,
} from "@udos/gridcore/terminal";
import {
  backTeletext,
  createTeletextReaderState,
  enterTeletextDigit,
  navigateTeletext,
  setTeletextStatus,
  stepTeletextSubpage,
  teletextEntryLabel,
  teletextReaderRegions,
  drawMosaicLine,
  drawMosaicRectangle,
  drawTeletextBarChart,
  fillMosaicRegion,
  imageToMosaicStamp,
  stampMosaic,
  clearMosaicRect,
  extractMosaicStamp,
  mosaicRect,
  type MosaicPoint,
  type MosaicRect,
  type MosaicStamp,
  type NamedMosaicStamp,
  BUILTIN_MOSAIC_STAMPS,
  nameMosaicStamp,
  renderReaderTeletextPage,
} from "@udos/gridcore/teletext";
import {
  PixelEditor,
  PixelAnimation,
  createPixelBuffer,
  createSymbolMap,
  deserializeSymbolMap,
  glyphBitmapToPixelBuffer,
  colourGlyphToPixelBuffer,
  gridBufferToPixelBuffer,
  pixelBufferToGridBuffer,
  serializeSymbolMap,
  measureInkBounds,
  type SymbolMap,
} from "@udos/gridcore/pixel";
import {
  renderSeed,
  placeSeed,
  patternToChar,
} from "../../grid-core/seeds/render-seed";
import { charToPattern } from "@udos/gridcore/seeds/render-seed";
import type { GridSeed } from "../../grid-core/seeds/grid-seed";
import uCodeWordmarkSeed from "@ucode-seeds/grids/uCode-wordmark.json";
import panelFrameSeed from "@ucode-seeds/grids/panel-frame.json";
import { loadLayerMap, loadLayerMapBuffers, renderLayerMapResolution } from "../../grid-core/seeds/load-layer-map";
import {
  childWorldAddresses,
  parentWorldAddress,
  parseWorldAddress,
  WORLD_LEVEL_STEP,
  adoptWorldStackV2,
  createWorldGrid,
  createWorldStack,
  validateWorldStack,
  WORLD_GRID_COLS,
  WORLD_GRID_ROWS,
  type WorldStackDocument,
  type WorldGridDocument,
} from "@udos/gridcore/world";
import { worldQuadrant } from "../../grid-core/seeds/world-quadrant";
import type { LayerMap } from "../../grid-core/seeds/layer-map";
import worldMapSeed from "@ucode-seeds/layers/world-map.json";
import moonMapSeed from "@ucode-seeds/layers/moon.json";
import regionMapSeed from "@ucode-seeds/layers/region.json";
import { TeletextPageProvider, type LibrarySnapshot } from "@udos/gridcore/teletext";
import {
  type VaultDoc,
  type VaultLibrary,
  TELETEXT_FASTEXT,
  DOC_PAGE_OFFSET,
  DOCS_PER_LIST_PAGE,
  buildTeletextLibraries,
  PUBLIC_LIBRARY_DEFS,
  ceefaxClock as gridcoreCeefaxClock,
  docScreens,
  docTitle,
  libraryForPage as gridcoreLibraryForPage,
  readLibrarySearchResponse,
  teletextContent as gridcoreTeletextContent,
} from "../../grid-core/teletext";

const shell = useShellStore();
const route = useRoute();
const router = useRouter();
const gridcoreSettings = useGridCoreSettingsStore();
const gridcorePresetClass = computed(
  () => `gridcore-surface--${gridcoreSettings.preset}`,
);

/* ─── Tab Definitions ─────────────────────────────────────────────── */
/** Approved tab order (Sprint 0 decision 4). Route ids are stable; only the
 *  presentation order changes here. */
const UCODE_TABS: TabDef[] = [
  { id: "terminal", label: "Terminal", icon: "terminal" },
  { id: "teletext", label: "Teletext", icon: "tv" },
  { id: "library", label: "Library", icon: "local_library" },
  { id: "glyphs", label: "Glyphs", icon: "font_download" },
  { id: "pixel", label: "Pixel", icon: "grid_on" },
  { id: "grid", label: "Grid", icon: "dashboard" },
  { id: "layer", label: "Layer", icon: "layers" },
  { id: "tools", label: "Tools", icon: "build" },
];

const VALID_UCODE_TABS = new Set(UCODE_TABS.map((tab) => tab.id));
const routeTab = String(route.query.tab || "");
const activeTab = ref(VALID_UCODE_TABS.has(routeTab) ? routeTab : "terminal");

const tabTitles: Record<string, string> = {
  terminal: "uCode — Terminal",
  teletext: "uCode — Teletext",
  pixel: "uCode — Pixel Editor",
  grid: "uCode — Grid Editor",
  layer: "uCode — Layer Surface",
  glyphs: "uCode — Glyph Inspector",
  library: "uCode — Software Library",
};

const currentTitle = computed(
  () => tabTitles[activeTab.value] || "uCode — GridCore",
);

interface SoftwareTitle {
  id: string;
  title: string;
  summary: string;
  year: number;
  platform: string;
  status: "research" | "configured" | "verified" | "enhanced" | "release";
  treatment: "authentic" | "enhanced" | "adapted";
  runtime: string;
  entry: string;
  evidence?: string;
  mediaPolicy: string;
  lensCoverage: string;
  skins: string[];
  controls: string[];
  available: boolean;
  launchable: boolean;
  launchBlockedReason?: string | null;
}

interface SoftwareTextAsset {
  path: string;
  available: boolean;
  text?: string;
  bytes?: number;
  reason?: string;
}

interface SoftwareTitleDetail {
  format: "ucode-library-title/1";
  title: SoftwareTitle;
  source: SoftwareTextAsset | null;
  learning: SoftwareTextAsset[];
  evidence: null | { edition?: string; engine?: string; licence?: string; entrySha256?: string };
  media: {
    policy: string;
    state: string;
    edition?: string;
    acceptedExtensions?: string[];
    checksums?: string[];
    licenceNotice?: string;
    nextStep?: string;
  };
}

const softwareTitles = ref<SoftwareTitle[]>([]);
const selectedSoftwareTitleId = ref<string | null>(null);
const softwareLibrarySearch = ref("");
const softwareLibraryStatus = ref("all");
const softwareLibraryLoading = ref(false);
const softwareLibraryError = ref<string | null>(null);
const softwareLaunchLoading = ref(false);
const softwareLaunchMessage = ref<string | null>(null);
const softwareLifecycleLoading = ref(false);
const softwareLifecycleMessage = ref<string | null>(null);
const softwareTitleDetail = ref<SoftwareTitleDetail | null>(null);
const softwareTitleDetailLoading = ref(false);
const selectedSoftwareTitle = computed(() =>
  softwareTitles.value.find((title) => title.id === selectedSoftwareTitleId.value) ??
  softwareTitles.value[0] ??
  null,
);
const filteredSoftwareTitles = computed(() => {
  const query = softwareLibrarySearch.value.trim().toLocaleLowerCase();
  return softwareTitles.value.filter((title) => {
    const statusMatches =
      softwareLibraryStatus.value === "all" ||
      (softwareLibraryStatus.value === "launchable" && title.launchable) ||
      title.status === softwareLibraryStatus.value;
    if (!statusMatches) return false;
    if (!query) return true;
    return [title.title, title.summary, title.platform, title.treatment, title.runtime]
      .join(" ")
      .toLocaleLowerCase()
      .includes(query);
  });
});
const softwareSourcePreview = computed(() => {
  const text = softwareTitleDetail.value?.source?.text || "";
  return text.length > 20_000 ? `${text.slice(0, 20_000)}\n… preview truncated` : text;
});

const softwareDetails = ref<HTMLElement>();

function selectSoftwareTitle(titleId: string): void {
  selectedSoftwareTitleId.value = titleId;
  softwareLaunchMessage.value = null;
  softwareLifecycleMessage.value = null;
  void loadSoftwareTitleDetail(titleId);
  if (window.matchMedia("(max-width: 50em)").matches) {
    void nextTick(() => {
      softwareDetails.value?.scrollIntoView({ block: "start" });
      softwareDetails.value?.focus({ preventScroll: true });
    });
  }
}

async function loadSoftwareTitleDetail(titleId: string): Promise<void> {
  softwareTitleDetailLoading.value = true;
  softwareTitleDetail.value = null;
  try {
    const response = await fetch(`${UCORE_API}/api/ucode/library/${encodeURIComponent(titleId)}`);
    if (!response.ok) throw new Error(`Title API returned ${response.status}`);
    const payload = await response.json() as SoftwareTitleDetail;
    if (payload.format !== "ucode-library-title/1") throw new Error("Unsupported title record");
    if (selectedSoftwareTitleId.value === titleId) softwareTitleDetail.value = payload;
  } catch (error) {
    if (selectedSoftwareTitleId.value === titleId) {
      softwareLifecycleMessage.value = error instanceof Error ? error.message : String(error);
    }
  } finally {
    if (selectedSoftwareTitleId.value === titleId) softwareTitleDetailLoading.value = false;
  }
}

async function inspectSelectedCapsule(action: "probe" | "verify"): Promise<void> {
  const title = selectedSoftwareTitle.value;
  if (!title) return;
  softwareLifecycleLoading.value = true;
  softwareLifecycleMessage.value = null;
  try {
    const response = await fetch(
      `${UCORE_API}/api/ucode/library/${encodeURIComponent(title.id)}/${action}`,
      { method: "POST" },
    );
    const payload = await response.json() as { state?: string; verified?: boolean; engine?: string; reason?: string };
    if (action === "verify") {
      softwareLifecycleMessage.value = payload.verified
        ? `Verified · ${payload.engine || title.runtime}`
        : payload.reason || "Compatibility evidence did not verify.";
    } else {
      softwareLifecycleMessage.value = payload.state === "available"
        ? `Available · ${title.runtime}${title.launchBlockedReason ? ` · ${title.launchBlockedReason}` : ""}`
        : payload.reason || "Capsule runtime is unavailable.";
    }
  } catch (error) {
    softwareLifecycleMessage.value = error instanceof Error ? error.message : String(error);
  } finally {
    softwareLifecycleLoading.value = false;
  }
}

async function loadSoftwareLibrary(): Promise<void> {
  softwareLibraryLoading.value = true;
  softwareLibraryError.value = null;
  try {
    const infoResponse = await fetch(`${UCORE_API}/api/ucode/info`);
    if (infoResponse.status === 404) {
      throw new Error("The running backend predates this uCode build. Restart uCore, then refresh the Library.");
    }
    if (!infoResponse.ok) throw new Error(`uCode runtime check returned ${infoResponse.status}`);
    const runtimeInfo = await infoResponse.json() as { format?: string; capabilities?: string[] };
    if (
      runtimeInfo.format !== "ucode-runtime/1" ||
      !runtimeInfo.capabilities?.includes("software-library.title-detail")
    ) {
      throw new Error("The running backend does not support this Software Library contract. Update or restart uCore.");
    }
    const response = await fetch(`${UCORE_API}/api/ucode/library`);
    if (!response.ok) throw new Error(`Library API returned ${response.status}`);
    const payload = await response.json() as { format?: string; titles?: SoftwareTitle[] };
    if (payload.format !== "ucode-library/1" || !Array.isArray(payload.titles)) {
      throw new Error("Library API returned an unsupported catalogue");
    }
    softwareTitles.value = payload.titles;
    if (!selectedSoftwareTitleId.value || !softwareTitles.value.some((title) => title.id === selectedSoftwareTitleId.value)) {
      selectedSoftwareTitleId.value = softwareTitles.value[0]?.id ?? null;
    }
    if (selectedSoftwareTitleId.value) void loadSoftwareTitleDetail(selectedSoftwareTitleId.value);
  } catch (error) {
    softwareLibraryError.value = error instanceof Error ? error.message : String(error);
  } finally {
    softwareLibraryLoading.value = false;
  }
}

async function launchSelectedSoftware(): Promise<void> {
  const title = selectedSoftwareTitle.value;
  if (!title || !title.launchable) return;
  softwareLaunchLoading.value = true;
  softwareLaunchMessage.value = null;
  try {
    const response = await fetch(`${UCORE_API}/api/ucode/library/${encodeURIComponent(title.id)}/launch`, { method: "POST" });
    const payload = await response.json() as { launchable?: boolean; protocol?: string; session?: string; titleId?: string; reason?: string };
    if (!response.ok || !payload.launchable || payload.protocol !== "ucode-session/1" || payload.session !== "capsule" || !payload.titleId) {
      throw new Error(payload.reason || `Launch API returned ${response.status}`);
    }
    softwareLaunchMessage.value = `Opening ${title.title} in Terminal…`;
    terminalMode.value = "capsule";
    terminalActiveCapsuleId = payload.titleId;
    activeTab.value = "terminal";
    await nextTick();
    terminalClearScreen(true);
    connectTerminalRuntime(payload.titleId);
  } catch (error) {
    softwareLaunchMessage.value = error instanceof Error ? error.message : String(error);
  } finally {
    softwareLaunchLoading.value = false;
  }
}

/* ─── Grid Configs ────────────────────────────────────────────────── */
const tabConfigs: Record<
  string,
  {
    cols: number;
    rows: number;
    font: string;
    cellSize: number;
    charWidth?: number;
    square?: boolean;
    fitExact?: boolean;
  }
> = {
  terminal: {
    cols: 42,
    rows: 27,
    font: "pressstart2p",
    cellSize: 20,
    square: true,
  },
  teletext: {
    cols: 40,
    rows: 25,
    font: "bedstead",
    cellSize: 20,
    fitExact: true,
  },
  pixel: { cols: 24, rows: 24, font: "bedstead", cellSize: 24 },
  grid: { cols: DEFAULT_GRID_EDITOR_COLS, rows: DEFAULT_GRID_EDITOR_ROWS, font: "pressstart2p", cellSize: 20, square: true },
  layer: { cols: WORLD_GRID_COLS, rows: WORLD_GRID_ROWS, font: "pressstart2p", cellSize: 20, square: true },
  glyphs: { cols: 16, rows: 12, font: "pressstart2p", cellSize: 24, square: true },
};

/* ─── Single-Canvas Tabs ──────────────────────────────────────────── */
const gridContainer = ref<HTMLDivElement>();
const glyphCanvasFrame = ref<HTMLDivElement>();
const terminalInputCapture = ref<HTMLTextAreaElement>();
const canvasCache = new Map<string, GridUICanvasElement>();
let activeCanvas: GridUICanvasElement | null = null;
/** True once the webfonts have settled, so glyph caches can be trusted. */
let fontsSettled = false;

/** Rebuild rasterised glyph caches after the webfont loads (see S1-6). */
function invalidateGlyphCaches(): void {
  for (const canvas of canvasCache.values()) canvas.invalidateGlyphCaches?.();
  activeCanvas?.invalidateGlyphCaches?.();
}
type TerminalSnapshot = {
  buffer: GridBuffer;
  scrollback: GridBuffer;
  scrollOffset: number;
  cursorX: number;
  cursorY: number;
  atLineStart: boolean;
};

let terminalSocket: WebSocket | null = null;
const terminalRuntimeState = ref("disconnected");
let terminalReconnectTimer: number | null = null;
let terminalReconnectAttempt = 0;
/** One persistent interpreter session. The public runtime selector is gone:
 *  Terminal always opens BBC BASIC, and a Library launch temporarily opens a
 *  capsule session in the same viewport. */
const terminalMode = ref<"basic" | "capsule">("basic");
let terminalSessionKind: "basic" | "capsule" = "basic";
let terminalActiveCapsuleId: string | null = null;
let terminalSnapshot: TerminalSnapshot | null = null;
let terminalPendingInput = "";
let terminalComposing = false;
let terminalCursorX = 0;
let terminalCursorY = 0;

/** Terminal content area (the PTY is 40×25); the grid adds a 1-cell black
 *  margin all round (42×27). */
const TERMINAL_COLS = 40;
const TERMINAL_ROWS = 25;
const TERMINAL_MARGIN = 1;
let terminalBuffer: GridBuffer | null = null;
let terminalScrollback: GridBuffer = [];
let terminalScrollOffset = 0;
const TERMINAL_SCROLLBACK_LIMIT = 1000;
let terminalAtLineStart = false;

/* ─── Shared Brush State (persists across Pixel/Grid tabs) ─────────── */
const PALETTE = PALETTE_DARK; // 8-colour MODE 7 — Grid/Layer editors
const PIXEL_PALETTE = PALETTE_PIXEL_32; // 32-colour — Pixel Editor

const TOOLS = [
  { id: "pencil", label: "Pencil", icon: "edit" },
  { id: "fill", label: "Flood fill", icon: "format_paint" },
  { id: "erase", label: "Eraser", icon: "ink_eraser" },
  { id: "eyedropper", label: "Eyedropper", icon: "colorize" },
  { id: "select", label: "Select", icon: "select_all" },
] as const;
const GRID_PRIMARY_TOOLS = TOOLS.filter((tool) =>
  ["pencil", "erase", "fill", "select"].includes(tool.id),
);

// Pixel Editor tools (true sub-cell 24×24 colour bitmap)
const PIXEL_TOOLS = [
  { id: "pencil", label: "Pencil", icon: "edit" },
  { id: "fill", label: "Flood fill", icon: "format_paint" },
  { id: "erase", label: "Eraser", icon: "ink_eraser" },
  { id: "eyedropper", label: "Eyedropper", icon: "colorize" },
  { id: "select", label: "Select", icon: "select_all" },
] as const;

const pixelTool = ref<
  "pencil" | "fill" | "erase" | "eyedropper" | "select"
>("pencil");
const showColorPopover = ref(false);

function hideColorPopover() {
  setTimeout(() => {
    showColorPopover.value = false;
  }, 200);
}
// Pixel Editor — fixed 24×24 sub-cell colour bitmap (per gridcore spec)
const pixelColor = ref(7);
const pixelIsDragging = ref(false);

/* ─── Pixel editor — font / symbol character map ───────────────────── */
// Wire the committed glyph atlases (the same deterministic bitmaps used by
// the Glyphs tab) into the Pixel Editor renderers. Without an atlas the
// renderer falls back to runtime fillText rasterisation, which diverges from
// the Glyphs tab and fails for the sextant/box glyphs.
const squareDotsW = registerDotsW(SQUARE_CELL);
const squareDotsH = registerDotsH(SQUARE_CELL);
const squareCellMeasurement = `${squareDotsW}×${squareDotsH} dots per cell`;
const pixelDotsW = squareDotsW * 3;
const pixelDotsH = squareDotsH * 3;
const pixelLatticeMeasurement = `${pixelDotsW}×${pixelDotsH} dots`;
const pixelCell = computed(() => ({ w: dotsToPx(pixelDotsW), h: dotsToPx(pixelDotsH) }));
/** Currently edited symbol (Unicode char). */
const pixelSymbol = ref("#");
/** The editable symbol library: codepoint → cell-sized bitmap. */
const symbolMap = ref<SymbolMap>(createSymbolMap());

/** Full Unicode code point of a character (astral-safe, e.g. 😀 U+1F600). */
function symbolCodePoint(ch: string): number | null {
  const cp = ch.codePointAt(0);
  return cp === undefined ? null : cp;
}

/** `U+XXXX` label for a character, padded for BMP but astral-safe. */
function symbolCodeLabel(ch: string): string {
  const cp = symbolCodePoint(ch);
  return cp === null
    ? ""
    : `U+${cp.toString(16).toUpperCase().padStart(4, "0")}`;
}

const pixelSymbolCode = computed(() => symbolCodeLabel(pixelSymbol.value));

/** Load the selected symbol's glyph from the font into the editor. */
function loadGlyphFromFont(preferred?: BitmapGlyphRenderer) {
  const code = symbolCodePoint(pixelSymbol.value);
  if (code === null) return;
  const renderer = preferred ?? (terminalGlyphRenderer.hasGlyph(code) ? terminalGlyphRenderer : bedsteadGlyphRenderer);
  const { w, h } = pixelCell.value;
  if (renderer.hasGlyph(code)) {
    // Rasterize the source glyph into the shared square bitmap work area.
    const bitmap = renderer.getBitmap(code);
    pixelEditor = new PixelEditor(
      glyphBitmapToPixelBuffer(
        bitmap,
        renderer.glyphW,
        renderer.glyphH,
        7,
        w,
        h,
      ),
      w,
      h,
    );
  } else {
    // Colour glyph (emoji/symbol): rasterise at the cell size and quantise
    // to the 32-colour palette, preserving the emoji's own colours.
    const rgba = renderer.rasterizeColour(code, w, h);
    pixelEditor = new PixelEditor(
      colourGlyphToPixelBuffer(rgba, PIXEL_PALETTE, w, h),
      w,
      h,
    );
  }
  renderPixelBuffer();
}

/** Store the current editor bitmap under the selected symbol. */
function saveGlyphToMap() {
  if (!pixelEditor) return;
  const code = symbolCodePoint(pixelSymbol.value);
  if (code === null) return;
  symbolMap.value.set(code, pixelEditor.buffer);
  pixelEditor.markSaved();
  pixelHistoryTick.value++;
}

/** Select a symbol: load its edited bitmap if present, else load the font glyph. */
function selectPixelSymbol(ch: string) {
  pixelSymbol.value = ch;
  const code = symbolCodePoint(ch);
  const stored = code === null ? undefined : symbolMap.value.get(code);
  const { w, h } = pixelCell.value;
  if (stored) {
    pixelEditor = new PixelEditor(stored, w, h);
    renderPixelBuffer();
  } else {
    loadGlyphFromFont();
  }
}

function exportSymbolLibrary() {
  const data = serializeSymbolMap(symbolMap.value);
  const blob = new Blob([JSON.stringify(data, null, 2)], {
    type: "application/json",
  });
  const url = URL.createObjectURL(blob);
  const a = document.createElement("a");
  a.href = url;
  a.download = "ucode-symbol-map.json";
  a.click();
  URL.revokeObjectURL(url);
}

function triggerSymbolImport() {
  symbolImportRef.value?.click();
}

function onSymbolImportFile(e: Event) {
  const file = (e.target as HTMLInputElement).files?.[0];
  if (!file) return;
  const reader = new FileReader();
  reader.onload = () => {
    try {
      symbolMap.value = deserializeSymbolMap(
        JSON.parse(reader.result as string),
      );
    } catch (err) {
      console.error("Symbol map import failed:", err);
    }
  };
  reader.readAsText(file);
  (e.target as HTMLInputElement).value = "";
}

const selectedFg = ref(7);
const selectedBg = ref(0);
const selectedChar = ref("#");
const currentTool = ref<
  "pencil" | "fill" | "erase" | "eyedropper" | "select"
>("pencil");

const selectedCharCode = computed(() =>
  selectedChar.value
    ? `U+${selectedChar.value.charCodeAt(0).toString(16).toUpperCase().padStart(4, "0")}`
    : "",
);

type GridAssetCell = GridStampCell & { assetId?: string };
const selectedGridAssetId = ref<string>();
function selectGridAsset(item: CharacterCatalogueEntry) {
  selectedGridAssetId.value = item.id;
  selectedChar.value = item.preview;
  currentTool.value = "pencil";
}

function gridBrush(): GridAssetCell {
  return {
    char: selectedChar.value, fg: selectedFg.value, bg: selectedBg.value,
    assetId: selectedGridAssetId.value,
  };
}

const gridRatios = ["1×1", "2×2", "2×3", "3×2", "4×4", "8×8"];
const gridBrushSize = ref("auto");
const gridlineSpacing = ref("2×2");
const singleCell = { w: 1, h: 1 };
let gridClipboard: GridBuffer | null = null;

const gridPitch = ref({ w: 2, h: 2 });

function parseGridRatio(ratio: string) {
  const [w, h] = ratio.split("×").map(Number);
  return { w, h };
}

function isDrawingGlyph(char: string): boolean {
  const code = symbolCodePoint(char);
  return code !== null && code >= 0x2500 && code <= 0x259f;
}

function usesSquareFootprint(char: string, asset?: CharacterCatalogueEntry): boolean {
  if (asset) return (asset.kind === "glyph" && asset.family === "terminal") ||
    (asset.kind === "symbol" && isDrawingGlyph(char));
  const code = symbolCodePoint(char);
  return (code !== null && code >= 0x20 && code <= 0x7e) || isDrawingGlyph(char);
}

function autoFootprint(char: string, asset?: CharacterCatalogueEntry) {
  const { w, h } = gridPitch.value;
  const side = Math.min(w, h);
  return usesSquareFootprint(char, asset) ? { w: side, h: side } : gridPitch.value;
}

const automaticBrushFootprint = computed(() => {
  const id = selectedGridAssetId.value;
  return autoFootprint(selectedChar.value, id ? gridAssetsById.value.get(id) : undefined);
});

function brushFootprint() {
  return gridBrushSize.value === "auto" ? automaticBrushFootprint.value : parseGridRatio(gridBrushSize.value);
}

function footprintOrigin(col: number, row: number, size = brushFootprint()) {
  return { col: col - col % size.w, row: row - row % size.h };
}

function updateGridlines() {
  if (!layerCanvas) return;
  layerCanvas.setAttribute("grid-step-x", String(gridPitch.value.w));
  layerCanvas.setAttribute("grid-step-y", String(gridPitch.value.h));
  layerCanvas.toggleAttribute("gridlines", gridlineSpacing.value !== "off");
}

watch(gridlineSpacing, (spacing) => {
  if (spacing !== "off") gridPitch.value = parseGridRatio(spacing);
  updateGridlines();
});
watch([automaticBrushFootprint, gridBrushSize, currentTool], () => renderLayerBuffer());

/* ─── Grid Layer State ────────────────────────────────────────────── */
let LAYER_COLS: number = DEFAULT_GRID_EDITOR_COLS;
let LAYER_ROWS: number = DEFAULT_GRID_EDITOR_ROWS;
const layerCols = ref(LAYER_COLS);
const layerRows = ref(LAYER_ROWS);

const VIEWPORT_PRESETS = GRID_PRESETS.filter((p) =>
  [
    "editor",
    "teletext",
    "terminal",
    "terminal-retro",
    "teletext-retro",
    "square-60",
    "square-80",
    "classic-40x30",
    "classic-80x60",
    "widescreen-80x45",
    "widescreen-128x72",
    "ultrawide-160x91",
  ].includes(p.name),
);
const viewportIndex = ref(0);
const currentPreset = computed(() => VIEWPORT_PRESETS[viewportIndex.value]);
const showPresets = ref(false);

function selectPreset(i: number) {
  viewportIndex.value = i;
  showPresets.value = false;
}

watch(viewportIndex, () => onPresetChange(currentPreset.value.name));

const layerCursorCol = ref(0);
const layerCursorRow = ref(0);
let layerBuffer: GridBuffer = createBuffer(LAYER_COLS, LAYER_ROWS);
let gridDocument = new GridEditor(layerBuffer);
const gridHistoryTick = ref(0);
const gridCanUndo = computed(() => {
  void gridHistoryTick.value;
  return gridDocument.canUndo;
});
const gridCanRedo = computed(() => {
  void gridHistoryTick.value;
  return gridDocument.canRedo;
});
const gridDirty = computed(() => {
  void gridHistoryTick.value;
  return gridDocument.dirty;
});
const gridSelection = computed(() => {
  void gridHistoryTick.value;
  return gridDocument.getSelection();
});
const gridHasClipboard = computed(() => {
  void gridHistoryTick.value;
  return gridDocument.hasClipboard;
});
let layerIsDragging = false;
let gridSelectionStart: { col: number; row: number } | null = null;

/* ─── Canvas refs & elements ──────────────────────────────────────── */
const layerViewportRef = ref<HTMLDivElement>();
const pixelCanvasRef = ref<HTMLDivElement>();
const importInputRef = ref<HTMLInputElement>();
const symbolImportRef = ref<HTMLInputElement>();

let layerCanvas: GridUICanvasElement | null = null;
let pixelCanvas: GridUICanvasElement | null = null;
let gridInitialized = false;

/* ─── Pixel Editor (true sub-cell colour bitmap) ─────────────────── */
let pixelEditor: PixelEditor | null = null;
let pixelAnimation: PixelAnimation | null = null;
const pixelOnionSkin = ref(false);
const pixelPlaying = ref(false);
let pixelPlaybackTimer: number | null = null;
let pixelPlaybackStartedAt = 0;
const pixelFrameTick = ref(0);
const pixelActiveFrame = computed(() => {
  void pixelFrameTick.value;
  return pixelAnimation?.active ?? 0;
});
const pixelFrameCount = computed(() => {
  void pixelFrameTick.value;
  return pixelAnimation?.length ?? 1;
});
const pixelFrames = computed(() => {
  void pixelFrameTick.value;
  return pixelAnimation?.list() ?? [];
});
const pixelFrameDuration = computed(() => {
  void pixelFrameTick.value;
  return pixelAnimation?.current().durationMs ?? 120;
});
let pixelSelectionStart: { x: number; y: number } | null = null;
const pixelHistoryTick = ref(0);
const pixelCanUndo = computed(() => {
  void pixelHistoryTick.value;
  return pixelEditor?.canUndo ?? false;
});
const pixelCanRedo = computed(() => {
  void pixelHistoryTick.value;
  return pixelEditor?.canRedo ?? false;
});
const pixelDirty = computed(() => {
  void pixelHistoryTick.value;
  return pixelEditor?.dirty ?? false;
});
const pixelSelection = computed(() => {
  void pixelHistoryTick.value;
  return pixelEditor?.getSelection() ?? null;
});
const pixelHasClipboard = computed(() => {
  void pixelHistoryTick.value;
  return pixelEditor?.hasClipboard ?? false;
});
/** Preview buffer: each pixel as a solid-colour cell for <gridui-canvas>. */
let pixelBuffer: GridBuffer = createBuffer(24, 24);
/** Ink bounding box of the current glyph (variable-width readout). */
const pixelInk = ref<{ w: number; h: number } | null>(null);

function renderPixelBuffer() {
  if (!pixelCanvas || !pixelEditor) return;
  const { w, h } = pixelCell.value;
  const pixels = pixelEditor.buffer;
  pixelAnimation?.update(pixels);
  pixelBuffer = pixelBufferToGridBuffer(pixels, w, h);
  if (pixelOnionSkin.value) {
    const previous = pixelAnimation?.previous()?.pixels;
    if (previous) {
      for (let index = 0; index < pixels.length; index++) {
        if (pixels[index] !== 0 || previous[index] === 0) continue;
        const row = Math.floor(index / w);
        const col = index % w;
        pixelBuffer[row][col] = { char: "█", fg: 5, bg: 0 };
      }
    }
  }
  const selection = pixelEditor.getSelection();
  if (selection) {
    for (let row = selection.y; row < selection.y + selection.height; row++) {
      for (let col = selection.x; col < selection.x + selection.width; col++) {
        const cell = pixelBuffer[row]?.[col];
        if (cell) pixelBuffer[row][col] = { ...cell, fg: cell.bg, bg: cell.fg, bold: true };
      }
    }
  }
  pixelCanvas.setBuffer(cloneBuffer(pixelBuffer));
  const b = measureInkBounds(pixels, w, h);
  pixelInk.value = b
    ? { w: b.maxX - b.minX + 1, h: b.maxY - b.minY + 1 }
    : null;
  pixelHistoryTick.value++;
}

function initPixelEditor() {
  if (!pixelCanvasRef.value) return;
  pixelCanvas?.remove();
  const { w, h } = pixelCell.value;
  const needsDocument = !pixelEditor || !pixelAnimation;
  if (needsDocument) {
    pixelEditor = new PixelEditor(createPixelBuffer(0, w, h), w, h);
    pixelAnimation = new PixelAnimation(pixelEditor.buffer, w, h);
    pixelFrameTick.value++;
  }
  pixelCanvas = createGridUICanvas({
    cols: w,
    rows: h,
    font: "pressstart2p",
    cellSize: 24,
    squareCells: true,
    gridlines: true,
    palette: "pixel",
  });
  pixelCanvas.style.flexShrink = "0";
  pixelCanvas.addEventListener("cell-click", onPixelCellClick as EventListener);
  pixelCanvas.addEventListener("cell-hover", onPixelCellHover as EventListener);
  pixelCanvasRef.value.appendChild(pixelCanvas);
  // Load the current symbol's glyph so the editor immediately reflects the
  // committed glyph atlas (same bitmaps as the Glyphs tab).
  if (needsDocument) loadGlyphFromFont();
  else renderPixelBuffer();
}

function paintPixelAt(x: number, y: number) {
  if (!pixelEditor) return;
  if (pixelTool.value === "select") {
    if (!pixelSelectionStart) pixelSelectionStart = { x, y };
    const left = Math.min(pixelSelectionStart.x, x);
    const top = Math.min(pixelSelectionStart.y, y);
    pixelEditor.select(
      left,
      top,
      Math.abs(x - pixelSelectionStart.x) + 1,
      Math.abs(y - pixelSelectionStart.y) + 1,
    );
    renderPixelBuffer();
    return;
  }
  if (pixelTool.value === "eyedropper") {
    pixelColor.value = pixelEditor.buffer[y * pixelEditor.width + x] ?? 0;
    pixelTool.value = "pencil";
    renderPixelBuffer();
    return;
  }
  if (pixelTool.value === "fill") {
    pixelEditor.floodFill(x, y, pixelColor.value);
  } else if (pixelTool.value === "erase") {
    pixelEditor.erase(x, y);
  } else {
    pixelEditor.paint(x, y, pixelColor.value);
  }
  renderPixelBuffer();
}

function onPixelCellClick(e: CustomEvent) {
  const { col, row } = e.detail || {};
  if (typeof col === "number" && typeof row === "number")
    paintPixelAt(col, row);
  if (pixelTool.value === "select") pixelSelectionStart = null;
}

function onPixelCellHover(e: CustomEvent) {
  if (!pixelIsDragging.value) return;
  const { col, row } = e.detail || {};
  if (typeof col === "number" && typeof row === "number")
    paintPixelAt(col, row);
}

function copyPixelSelection(): void {
  pixelEditor?.copy();
  pixelHistoryTick.value++;
}

function cutPixelSelection(): void {
  pixelEditor?.cut();
  renderPixelBuffer();
}

function pastePixelSelection(): void {
  const selection = pixelEditor?.getSelection();
  pixelEditor?.paste(selection?.x ?? 0, selection?.y ?? 0);
  renderPixelBuffer();
}

function flipPixelSelection(horizontal: boolean): void {
  pixelEditor?.flipSelection(horizontal);
  renderPixelBuffer();
}

function rotatePixelSelection(clockwise: boolean): void {
  pixelEditor?.rotateSelection(clockwise);
  renderPixelBuffer();
}

function movePixelSelection(dx: number, dy: number): void {
  pixelEditor?.moveSelection(dx, dy);
  renderPixelBuffer();
}

function addPixelFrame(): void {
  if (!pixelAnimation || !pixelEditor) return;
  pixelAnimation.update(pixelEditor.buffer);
  const frame = pixelAnimation.add();
  pixelEditor = new PixelEditor(frame.pixels, pixelCell.value.w, pixelCell.value.h);
  pixelFrameTick.value++;
  renderPixelBuffer();
}

function duplicatePixelFrame(): void {
  if (!pixelAnimation || !pixelEditor) return;
  pixelAnimation.update(pixelEditor.buffer);
  const frame = pixelAnimation.duplicate();
  pixelEditor = new PixelEditor(frame.pixels, pixelCell.value.w, pixelCell.value.h);
  pixelFrameTick.value++;
  renderPixelBuffer();
}

function deletePixelFrame(): void {
  if (!pixelAnimation) return;
  pixelAnimation.delete();
  const frame = pixelAnimation.current();
  pixelEditor = new PixelEditor(frame.pixels, pixelCell.value.w, pixelCell.value.h);
  pixelFrameTick.value++;
  renderPixelBuffer();
}

function selectPixelFrame(index: number): void {
  if (!pixelAnimation || !pixelEditor) return;
  pixelAnimation.update(pixelEditor.buffer);
  pixelAnimation.select(index);
  const frame = pixelAnimation.current();
  pixelEditor = new PixelEditor(frame.pixels, pixelCell.value.w, pixelCell.value.h);
  pixelFrameTick.value++;
  renderPixelBuffer();
}

function setPixelFrameDuration(event: Event): void {
  pixelAnimation?.setDuration(Number((event.target as HTMLInputElement).value));
  pixelFrameTick.value++;
}

function togglePixelPlayback(): void {
  if (pixelPlaying.value) {
    stopPixelPlayback();
    return;
  }
  if (!pixelAnimation || pixelAnimation.length < 2) return;
  pixelAnimation.update(pixelEditor?.buffer ?? pixelAnimation.current().pixels);
  pixelPlaying.value = true;
  pixelPlaybackStartedAt = performance.now();
  pixelPlaybackTimer = window.setInterval(() => {
    if (!pixelAnimation || activeTab.value !== "pixel") return;
    const index = pixelAnimation.frameIndexAt(performance.now() - pixelPlaybackStartedAt);
    if (index !== pixelAnimation.active) {
      pixelAnimation.select(index);
      const frame = pixelAnimation.current();
      pixelEditor = new PixelEditor(frame.pixels, pixelCell.value.w, pixelCell.value.h);
      pixelFrameTick.value++;
      renderPixelBuffer();
    }
  }, 16);
}

function stopPixelPlayback(): void {
  pixelPlaying.value = false;
  if (pixelPlaybackTimer !== null) {
    clearInterval(pixelPlaybackTimer);
    pixelPlaybackTimer = null;
  }
}

function fillPixelEditor() {
  pixelEditor?.fill(pixelColor.value);
  renderPixelBuffer();
}

function clearPixelEditor() {
  pixelEditor?.clear();
  renderPixelBuffer();
}

function undoPixel() {
  pixelEditor?.undo();
  renderPixelBuffer();
}

function redoPixel() {
  pixelEditor?.redo();
  renderPixelBuffer();
}

function onPixelKeydown(event: KeyboardEvent): void {
  if ((event.metaKey || event.ctrlKey) && event.key.toLowerCase() === "z") {
    event.preventDefault();
    if (event.shiftKey) redoPixel();
      else undoPixel();
    return;
  }
  if ((event.metaKey || event.ctrlKey) && event.key.toLowerCase() === "c") {
    event.preventDefault();
    copyPixelSelection();
  } else if ((event.metaKey || event.ctrlKey) && event.key.toLowerCase() === "x") {
    event.preventDefault();
    cutPixelSelection();
  } else if ((event.metaKey || event.ctrlKey) && event.key.toLowerCase() === "v") {
    event.preventDefault();
    pastePixelSelection();
  }
}

function exportPixelData() {
  if (!pixelEditor || !pixelAnimation) return;
  const { w, h } = pixelCell.value;
  pixelAnimation.update(pixelEditor.buffer);
  downloadJson(pixelAnimation.serialize(), `pixel-animation-${w}x${h}.json`);
  pixelEditor.markSaved();
  pixelHistoryTick.value++;
}

/* ─── Grid Tab (Layer Editor) ─────────────────────────────────────── */

function initGridEditor() {
  destroyGridEditor();
  if (!layerViewportRef.value) return;

  layerCanvas = createGridUICanvas({
    cols: LAYER_COLS,
    rows: LAYER_ROWS,
    font: "pressstart2p",
    cellSize: 24,
    squareCells: true,
  });
  updateGridlines();
  layerCanvas.setAttribute("glyph-fit", "contain");
  layerCanvas.style.flexShrink = "0";
  layerViewportRef.value.appendChild(layerCanvas);

  if (!gridInitialized) {
    loadGridEditorDemo();
    gridInitialized = true;
  }
  renderLayerBuffer();
}

function loadGridEditorDemo() {
  layerBuffer = createBuffer(LAYER_COLS, LAYER_ROWS);
  resetGridDocument(layerBuffer);
}

/** Load a connected-cell seed (wordmark / panel frame) into the layer buffer. */
function loadSeedDemo(name: "wordmark" | "frame") {
  const seed: GridSeed =
    name === "wordmark"
      ? (uCodeWordmarkSeed as GridSeed)
      : (panelFrameSeed as GridSeed);
  layerBuffer = createBuffer(LAYER_COLS, LAYER_ROWS);
  const originCol = Math.max(0, Math.floor((LAYER_COLS - seed.cols) / 2));
  const originRow = Math.max(1, Math.floor((LAYER_ROWS - seed.rows) / 2));
  placeSeed(layerBuffer, seed, originCol, originRow);
  resetGridDocument(layerBuffer, false);
  layerCursorCol.value = 0;
  layerCursorRow.value = 0;
  renderLayerBuffer();
}

function destroyGridEditor() {
  layerCanvas?.remove();
  layerCanvas = null;
}

function renderLayerBuffer() {
  if (!layerCanvas) return;
  const buf = cloneBuffer(layerBuffer);
  const selection = gridDocument.getSelection();
  if (selection) {
    for (let row = selection.y; row < selection.y + selection.h; row++) {
      for (let col = selection.x; col < selection.x + selection.w; col++) {
        const cell = buf[row]?.[col];
        if (cell) buf[row][col] = { ...cell, fg: cell.bg, bg: cell.fg, bold: true };
      }
    }
  }
  const size = currentTool.value === "pencil" ? brushFootprint() : singleCell;
  const { col, row } = footprintOrigin(layerCursorCol.value, layerCursorRow.value, size);
  layerCanvas.setBuffer(buf, gridGlyphPreviews(buf), {
    x: col,
    y: row,
    w: Math.min(size.w, LAYER_COLS - col),
    h: Math.min(size.h, LAYER_ROWS - row),
  });
}

function gridGlyphPreviews(buffer: GridBuffer) {
  const cols = buffer[0]?.length ?? 0;
  const previews = new Map<number, GlyphPreview>();
  buffer.forEach((row, y) => row.forEach((cell: GridAssetCell, x) => {
    const asset = cell.assetId ? gridAssetsById.value.get(cell.assetId) : undefined;
    const mosaic = asset && mosaicAssetPattern(asset.id);
    const preview = mosaic ?? (asset && glyphPreview(asset));
    if (preview) previews.set(y * cols + x, preview);
    else if (cell.mosaic && cell.char !== "█") {
      previews.set(y * cols + x, { pattern: charToPattern(cell.char), separated: false });
    }
  }));
  return previews;
}

function resetGridDocument(buffer: GridBuffer, saved = true): void {
  layerBuffer = cloneBuffer(buffer);
  gridDocument = new GridEditor(layerBuffer);
  gridClipboard = null;
  if (saved) gridDocument.markSaved();
  gridHistoryTick.value++;
}

function commitGridEdit(operation: (draft: GridBuffer) => void): void {
  gridDocument.mutate(operation);
  layerBuffer = gridDocument.buffer;
  gridHistoryTick.value++;
  renderLayerBuffer();
}

function undoGridEdit(): void {
  gridDocument.undo();
  layerBuffer = gridDocument.buffer;
  gridHistoryTick.value++;
  renderLayerBuffer();
}

function redoGridEdit(): void {
  gridDocument.redo();
  layerBuffer = gridDocument.buffer;
  gridHistoryTick.value++;
  renderLayerBuffer();
}

/* ─── Grid Tab — Interaction ──────────────────────────────────────── */

function onLayerKeydown(e: KeyboardEvent) {
  if (activeTab.value !== "grid") return;
  if ((e.metaKey || e.ctrlKey) && e.key.toLowerCase() === "z") {
    e.preventDefault();
    if (e.shiftKey) redoGridEdit();
    else undoGridEdit();
    return;
  }
  if ((e.metaKey || e.ctrlKey) && e.key.toLowerCase() === "c") {
    e.preventDefault();
    copyGridSelection();
    return;
  }
  if ((e.metaKey || e.ctrlKey) && e.key.toLowerCase() === "x") {
    e.preventDefault();
    cutGridSelection();
    return;
  }
  if ((e.metaKey || e.ctrlKey) && e.key.toLowerCase() === "v") {
    e.preventDefault();
    pasteGridSelection();
    return;
  }
  switch (e.key) {
    case "ArrowLeft":
      e.preventDefault();
      layerCursorCol.value = Math.max(0, layerCursorCol.value - 1);
      renderLayerBuffer();
      break;
    case "ArrowRight":
      e.preventDefault();
      layerCursorCol.value = Math.min(LAYER_COLS - 1, layerCursorCol.value + 1);
      renderLayerBuffer();
      break;
    case "ArrowUp":
      e.preventDefault();
      layerCursorRow.value = Math.max(0, layerCursorRow.value - 1);
      renderLayerBuffer();
      break;
    case "ArrowDown":
      e.preventDefault();
      layerCursorRow.value = Math.min(LAYER_ROWS - 1, layerCursorRow.value + 1);
      renderLayerBuffer();
      break;
    case "Tab":
      e.preventDefault();
      {
        const tools = TOOLS.map((t) => t.id);
        const idx = tools.indexOf(currentTool.value);
        currentTool.value = tools[
          (idx + 1) % tools.length
        ] as typeof currentTool.value;
      }
      break;
    default:
      if (e.key.length === 1 && !e.ctrlKey && !e.metaKey && !e.altKey) {
        e.preventDefault();
        const size = gridBrushSize.value === "auto" ? autoFootprint(e.key) : brushFootprint();
        const { col: lx, row: ly } = footprintOrigin(layerCursorCol.value, layerCursorRow.value, size);
        if (lx >= 0 && lx < LAYER_COLS && ly >= 0 && ly < LAYER_ROWS) {
          commitGridEdit((draft) => {
            stampBuffer(draft, lx, ly, size, {
              char: e.key,
              fg: selectedFg.value,
              bg: selectedBg.value,
            });
          });
        }
      }
      break;
  }
}

function onLayerPointerDown(e: PointerEvent) {
  const start = layerCellFromMouse(e);
  if (!start || e.button !== 0) return;
  layerIsDragging = true;
  layerCursorCol.value = start.col;
  layerCursorRow.value = start.row;
  const pencilStroke = currentTool.value === "pencil";
  const spacing = pencilStroke ? brushFootprint() : singleCell;
  let lastCell = footprintOrigin(start.col, start.row, spacing);
  if (currentTool.value === "select") {
    gridSelectionStart = start;
    selectGridRegion(start.col, start.row, 1, 1);
    gridHistoryTick.value++;
    renderLayerBuffer();
  } else {
    doLayerPaint();
  }
  const onMove = (ev: PointerEvent) => {
    if (!layerIsDragging || !layerCanvas) return;
    const hit = layerCellFromMouse(ev);
    if (!hit) return;
    const cell = footprintOrigin(hit.col, hit.row, spacing);
    if (cell.col !== lastCell.col || cell.row !== lastCell.row) {
      const previous = lastCell;
      lastCell = cell;
      const { col, row } = cell;
      layerCursorCol.value = col;
      layerCursorRow.value = row;
      if (currentTool.value === "select" && gridSelectionStart) {
        const x = Math.min(gridSelectionStart.col, col);
        const y = Math.min(gridSelectionStart.row, row);
        selectGridRegion(
          x,
          y,
          Math.abs(col - gridSelectionStart.col) + 1,
          Math.abs(row - gridSelectionStart.row) + 1,
        );
        gridHistoryTick.value++;
        renderLayerBuffer();
      } else if (pencilStroke) {
        const dx = (col - previous.col) / spacing.w;
        const dy = (row - previous.row) / spacing.h;
        const steps = Math.max(Math.abs(dx), Math.abs(dy));
        const brush = gridBrush();
        commitGridEdit((draft) => {
          for (let step = 1; step <= steps; step++) {
            const x = previous.col + Math.round(dx * step / steps) * spacing.w;
            const y = previous.row + Math.round(dy * step / steps) * spacing.h;
            stampBuffer(draft, x, y, spacing, brush);
          }
        });
      } else {
        doLayerPaint();
      }
    }
  };
  const onUp = () => {
    layerIsDragging = false;
    gridSelectionStart = null;
    document.removeEventListener("pointermove", onMove);
    document.removeEventListener("pointerup", onUp);
    document.removeEventListener("pointercancel", onUp);
  };
  document.addEventListener("pointermove", onMove);
  document.addEventListener("pointerup", onUp);
  document.addEventListener("pointercancel", onUp);
}

function layerCellFromMouse(event: PointerEvent): { col: number; row: number } | null {
  if (!layerCanvas) return null;
  const rect = layerCanvas.getBoundingClientRect();
  if (!rect.width || !rect.height) return null;
  const col = Math.floor(((event.clientX - rect.left) / rect.width) * LAYER_COLS);
  const row = Math.floor(((event.clientY - rect.top) / rect.height) * LAYER_ROWS);
  return col >= 0 && col < LAYER_COLS && row >= 0 && row < LAYER_ROWS
    ? { col, row }
    : null;
}

function selectGridRegion(x: number, y: number, w: number, h: number): void {
  let right = x + w;
  let bottom = y + h;
  // Widen the selection until every intersected glyph is fully included.
  while (true) {
    const before = [x, y, right, bottom];
    for (const stamp of intersectingStamps(layerBuffer, x, y, { w: right - x, h: bottom - y })) {
      x = Math.min(x, stamp.x);
      y = Math.min(y, stamp.y);
      right = Math.min(LAYER_COLS, Math.max(right, stamp.x + stamp.span.w));
      bottom = Math.min(LAYER_ROWS, Math.max(bottom, stamp.y + stamp.span.h));
    }
    if (before[0] === x && before[1] === y && before[2] === right && before[3] === bottom) break;
  }
  gridDocument.select(x, y, right - x, bottom - y);
}

function doLayerPaint() {
  const col = layerCursorCol.value;
  const row = layerCursorRow.value;
  if (!layerBuffer[row]?.[col]) return;
  if (currentTool.value === "select") return;
  if (currentTool.value === "eyedropper") {
    const cell: GridAssetCell = intersectingStamps(layerBuffer, col, row, singleCell)[0]?.cell ?? layerBuffer[row][col];
    selectedFg.value = cell.fg;
    selectedBg.value = cell.bg;
    selectedChar.value = cell.char;
    selectedGridAssetId.value = cell.assetId;
    const ratio = cell.span ? `${cell.span.w}×${cell.span.h}` : "1×1";
    gridBrushSize.value = gridRatios.includes(ratio) ? ratio : "auto";
    currentTool.value = "pencil";
    renderLayerBuffer();
    return;
  }
  commitGridEdit((draft) => {
    switch (currentTool.value) {
      case "erase":
        stampBuffer(draft, col, row, singleCell, { char: " ", fg: 7, bg: 0 });
        break;
      case "fill":
        floodFillBuffer(draft, col, row, gridBrush());
        break;
      default: {
        const size = brushFootprint();
        const origin = footprintOrigin(col, row, size);
        stampBuffer(draft, origin.col, origin.row, size, gridBrush());
      }
    }
  });
}

function floodFillBuffer(
  buffer: GridBuffer,
  startX: number,
  startY: number,
  brush: GridAssetCell,
) {
  const occupied = new Set<number>();
  for (const { x, y, span } of intersectingStamps(buffer, 0, 0, { w: LAYER_COLS, h: LAYER_ROWS })) {
    for (let row = y; row < Math.min(y + span.h, LAYER_ROWS); row++) {
      for (let col = x; col < Math.min(x + span.w, LAYER_COLS); col++) {
        occupied.add(row * LAYER_COLS + col);
      }
    }
  }
  if (occupied.has(startY * LAYER_COLS + startX)) {
    stampBuffer(buffer, startX, startY, singleCell, brush);
    return;
  }
  const target: GridAssetCell = buffer[startY][startX];
  const matches = (cell: GridAssetCell) =>
    cell.char === target.char && cell.fg === target.fg && cell.bg === target.bg &&
    cell.assetId === target.assetId && cell.mosaic === target.mosaic;
  if (matches(brush)) return;
  const stack: [number, number][] = [[startX, startY]];
  const visited = new Set<number>();
  while (stack.length > 0) {
    const [cx, cy] = stack.pop()!;
    if (cx < 0 || cx >= LAYER_COLS || cy < 0 || cy >= LAYER_ROWS) continue;
    const key = cy * LAYER_COLS + cx;
    if (visited.has(key) || occupied.has(key)) continue;
    visited.add(key);
    const cell = buffer[cy][cx];
    if (!matches(cell)) continue;
    buffer[cy][cx] = { ...brush };
    stack.push([cx - 1, cy], [cx + 1, cy], [cx, cy - 1], [cx, cy + 1]);
  }
}

function clearLayer() {
  gridDocument.replace(createBuffer(LAYER_COLS, LAYER_ROWS));
  layerBuffer = gridDocument.buffer;
  gridHistoryTick.value++;
  renderLayerBuffer();
}

function copyGridSelection(): void {
  const selection = gridDocument.getSelection();
  if (!selection) return;
  selectGridRegion(selection.x, selection.y, selection.w, selection.h);
  gridClipboard = gridDocument.copy();
  gridHistoryTick.value++;
}

function cutGridSelection(): void {
  copyGridSelection();
  const selection = gridDocument.getSelection();
  if (!selection) return;
  commitGridEdit((draft) => {
    for (let y = selection.y; y < selection.y + selection.h; y++) {
      for (let x = selection.x; x < selection.x + selection.w; x++) {
        draft[y][x] = { char: " ", fg: 7, bg: 0 };
      }
    }
  });
}

function pasteGridSelection(): void {
  if (!gridClipboard) return;
  const clipboard = gridClipboard;
  commitGridEdit((draft) => {
    clipboard.forEach((row, y) => row.forEach((cell: GridStampCell, x) => {
      if (cell.char !== " " || cell.bg !== 0) {
        stampBuffer(draft, layerCursorCol.value + x, layerCursorRow.value + y, cell.span ?? singleCell, cell);
      }
    }));
  });
}
function fillLayer() {
  commitGridEdit((draft) => {
    for (let r = 0; r < LAYER_ROWS; r++)
      for (let c = 0; c < LAYER_COLS; c++)
        draft[r][c] = {
          char: selectedChar.value,
          fg: selectedFg.value,
          bg: selectedBg.value,
        };
  });
}

function scaleGridBuffer(buffer: GridBuffer, cols: number, rows: number): GridBuffer {
  const stamps = intersectingStamps(buffer, 0, 0, { w: buffer[0].length, h: buffer.length });
  for (const { x, y } of stamps) buffer[y][x] = { char: " ", fg: 7, bg: 0 };
  const resized = scaleBuffer(buffer, cols, rows);
  for (const { x, y, cell, span } of stamps) {
    stampBuffer(resized, Math.floor(x * cols / buffer[0].length), Math.floor(y * rows / buffer.length), span, cell);
  }
  return resized;
}

function onPresetChange(name: string) {
  const p = GRID_PRESETS.find((x) => x.name === name);
  if (!p) return;
  const oldBuffer = cloneBuffer(layerBuffer);
  LAYER_COLS = p.cols;
  LAYER_ROWS = p.rows;
  layerCols.value = p.cols;
  layerRows.value = p.rows;
  if (activeTab.value === "grid" || activeTab.value === "layer") {
    layerBuffer = scaleGridBuffer(oldBuffer, p.cols, p.rows);
    resetGridDocument(layerBuffer, false);
    layerCursorCol.value = 0;
    layerCursorRow.value = 0;
    destroyGridEditor();
    nextTick(() => initGridEditor());
  } else {
    const cfg = tabConfigs[activeTab.value];
    if (cfg) {
      cfg.cols = p.cols;
      cfg.rows = p.rows;
    }
    const tab = activeTab.value;
    const old = canvasCache.get(tab);
    if (old) {
      old.remove();
      canvasCache.delete(tab);
    }
    nextTick(() => initGrid(tab));
  }
}

/* ─── Layer resize ──────────────────────────────────────────────── */
function onLayerResize() {
  const newCols = Math.max(4, Math.min(256, layerCols.value));
  const newRows = Math.max(4, Math.min(256, layerRows.value));
  if (newCols === LAYER_COLS && newRows === LAYER_ROWS) return;
  const oldBuffer = cloneBuffer(layerBuffer);
  LAYER_COLS = newCols;
  LAYER_ROWS = newRows;
  layerCols.value = newCols;
  layerRows.value = newRows;
  layerBuffer = scaleGridBuffer(oldBuffer, newCols, newRows);
  resetGridDocument(layerBuffer, false);
  layerCursorCol.value = Math.min(layerCursorCol.value, newCols - 1);
  layerCursorRow.value = Math.min(layerCursorRow.value, newRows - 1);
  destroyGridEditor();
  nextTick(() => initGridEditor());
}

/* ─── Lifecycle ───────────────────────────────────────────────────── */
onMounted(() => {
  teletextSpreadMedia.addEventListener("change", updateTeletextSpread);
  teletextFourPageMedia.addEventListener("change", updateTeletextSpread);
  if (activeTab.value === "pixel") initPixelEditor();
  else if (activeTab.value === "grid") initGridEditor();
  else if (activeTab.value === "library") void loadSoftwareLibrary();
  else if (gridContainer.value) initGrid(activeTab.value);
  startTeletextClock();
  window.addEventListener("online", updateTeletextConnectivity);
  window.addEventListener("offline", updateTeletextConnectivity);
  // Codepoints outside the baked atlas are rasterised from the webfont, so a
  // cache built before it loads would keep fallback glyphs. Rebuild once the
  // fonts settle, whatever the tab drew first.
  void document.fonts?.ready.then(() => {
    fontsSettled = true;
    invalidateGlyphCaches();
  });
});

onUnmounted(() => {
  teletextSpreadMedia.removeEventListener("change", updateTeletextSpread);
  teletextFourPageMedia.removeEventListener("change", updateTeletextSpread);
  stopTeletextClock();
  stopPixelPlayback();
  window.removeEventListener("online", updateTeletextConnectivity);
  window.removeEventListener("offline", updateTeletextConnectivity);
  disconnectTerminalRuntime();
  canvasCache.forEach((el) => el.remove());
  canvasCache.clear();
  activeCanvas = null;
  layerCanvas?.remove();
  pixelCanvas?.remove();
  layerCanvas = null;
  pixelCanvas = null;
});

/* ─── Single-Canvas Tab Management ────────────────────────────────── */
function initGrid(tabId: string) {
  const container = tabId === "glyphs" ? glyphCanvasFrame.value : gridContainer.value;
  if (!container) return;
  const cfg = tabConfigs[tabId];
  const font = cfg.font;
  if (activeCanvas) activeCanvas.style.display = "none";
  let el = canvasCache.get(tabId);
  if (!el) {
    el = createGridUICanvas({
      cols: cfg.cols,
      rows: cfg.rows,
      font,
      cellSize: cfg.cellSize,
      squareCells: cfg.square,
      fitExact: cfg.fitExact,
    });
    if (cfg.charWidth) el.setAttribute("char-width", String(cfg.charWidth));
    if (tabId === "layer") el.addEventListener("cell-click", onWorldCellClick as EventListener);
    if (tabId === "glyphs") {
      el.setAttribute("glyph-fit", "contain");
      el.setAttribute("fit-width", "");
      el.addEventListener("cell-click", onGlyphCellClick as EventListener);
    }
    el.style.flexShrink = "0";
    container.appendChild(el);
    canvasCache.set(tabId, el);
    activeCanvas = el;
    loadTabContent(tabId);
    const canvas = el;
    nextTick(() => {
      canvas.refit();
      if (fontsSettled) canvas.invalidateGlyphCaches?.();
    });
  } else {
    el.setAttribute("cols", String(cfg.cols));
    el.setAttribute("rows", String(cfg.rows));
    el.setAttribute("font", font);
    if (cfg.square) el.setAttribute("square-cells", "");
    else el.removeAttribute("square-cells");
    if (cfg.fitExact) el.setAttribute("fit-exact", "");
    else el.removeAttribute("fit-exact");
    if (cfg.charWidth) el.setAttribute("char-width", String(cfg.charWidth));
    else el.removeAttribute("char-width");
    el.style.display = "";
    void el.offsetHeight;
    if (!container.contains(el)) container.appendChild(el);
    activeCanvas = el;
    loadTabContent(tabId);
    const canvas = el;
    nextTick(() => canvas.refit());
  }
}

watch(activeTab, (newTab, oldTab) => {
  if (oldTab === "grid" && newTab === "layer" && editingWorldAddress.value) {
    const edited = cloneBuffer(layerBuffer);
    const buffer = edited.length === WORLD_GRID_ROWS && edited[0]?.length === WORLD_GRID_COLS
      ? edited
      : scaleGridBuffer(edited, WORLD_GRID_COLS, WORLD_GRID_ROWS);
    const grids = worldStack.value.grids.map((grid) =>
      grid.address === editingWorldAddress.value ? { ...grid, buffer } : grid,
    );
    worldStack.value = { ...worldStack.value, grids };
    editingWorldAddress.value = null;
  }
  if (route.query.tab !== newTab) {
    router.replace({ query: { ...route.query, tab: newTab, page: newTab === "teletext" ? String(teletextPage.value) : undefined } });
  }
  if (oldTab === "terminal" && newTab !== "terminal") {
    saveTerminalView();
    disconnectTerminalRuntime();
  }
  terminalCursorX = 0;
  terminalCursorY = 0;
  // Tear down previous grid editor
  layerCanvas?.remove();
  layerCanvas = null;
  // Tear down pixel editor if leaving
  if (newTab !== "pixel") {
    pixelCanvas?.remove();
    pixelCanvas = null;
  }
  nextTick(() => {
    if (newTab === "pixel") initPixelEditor();
    else if (newTab === "grid") initGridEditor();
    else if (newTab === "library") void loadSoftwareLibrary();
    else if (gridContainer.value) initGrid(newTab);
  });
});

watch(
  () => route.query.tab,
  (tab) => {
    const normalized = String(tab || "terminal");
    if (VALID_UCODE_TABS.has(normalized)) activeTab.value = normalized;
  },
);

function loadTabContent(tabId?: string) {
  const id = tabId || activeTab.value;
  switch (id) {
    case "terminal":
      void loadDepotStatus();
      loadTerminalRuntime();
      break;
    case "teletext":
      renderTeletextPage();
      if (isSonicCataloguePage(teletextPage.value)) void loadSonicTeletextCatalogue();
      if (!vaultLoaded.value) void loadVaultContent();
      else void fetchDocContentForPage(teletextPage.value);
      break;
    case "layer":
      initializeWorldStack();
      renderWorldGrid();
      break;
    case "glyphs":
      loadGlyphInspector();
      break;
  }
}

function reloadGrid() {
  if (activeTab.value === "pixel") {
    initPixelEditor();
  } else if (activeTab.value === "grid") {
    loadGridEditorDemo();
  } else if (activeTab.value === "layer") {
    worldStackReady.value = false;
    initializeWorldStack();
    renderWorldGrid();
  } else if (activeTab.value === "teletext") {
    vaultLoaded.value = false;
    vaultDocCache.clear();
    void loadVaultContent();
  } else if (activeTab.value === "library") {
    void loadSoftwareLibrary();
  } else loadTabContent();
}

/* ─── Export/Import ────────────────────────────────────────────────── */
function getExportBuffer(): GridBuffer {
  if (activeTab.value === "pixel") return pixelBuffer;
  if (activeTab.value === "grid") return layerBuffer;
  if (activeTab.value === "layer") return layerComposer.compose();
  if (activeCanvas) return activeCanvas.buffer;
  return createBuffer(40, 25);
}

function exportGrid() {
  if (activeTab.value === "pixel") {
    exportPixelData();
    return;
  }
  if (activeTab.value === "layer") {
    downloadJson(worldStack.value, "ucode-world-stack.json");
    return;
  }
  const buf = getExportBuffer();
  const cols = buf.length > 0 ? buf[0].length : 40;
  const rows = buf.length;
  const data = {
    format: "ucode-grid-v1",
    cols,
    rows,
    cells: buf.map((row) => row.map((c: GridAssetCell) => ({ c: c.char, f: c.fg, b: c.bg, asset: c.assetId, mosaic: c.mosaic, span: c.span }))),
  };
  downloadJson(data, `ucode-grid-${cols}x${rows}.json`);
  if (activeTab.value === "grid") {
    gridDocument.markSaved();
    gridHistoryTick.value++;
  }
}

function downloadJson(data: unknown, filename: string): void {
  const blob = new Blob([JSON.stringify(data, null, 2)], { type: "application/json" });
  const url = URL.createObjectURL(blob);
  const a = document.createElement("a");
  a.href = url;
  a.download = filename;
  a.click();
  URL.revokeObjectURL(url);
}

function triggerImport() {
  importInputRef.value?.click();
}

function onImportFile(e: Event) {
  const file = (e.target as HTMLInputElement).files?.[0];
  if (!file) return;
  const reader = new FileReader();
  reader.onload = () => {
    try {
      const data = JSON.parse(reader.result as string);
      if (activeTab.value === "layer" && (data.format === "ucode-world-stack-v3" || data.format === "ucode-world-stack-v2")) {
        // v2 has no place to record a seam, so it is adopted rather than extended in place.
        const candidate = data.format === "ucode-world-stack-v2" ? adoptWorldStackV2(data).stack : data;
        if (!validateWorldStack(candidate)) throw new Error("Invalid World stack document");
        worldStack.value = candidate;
        worldStackReady.value = true;
        renderWorldGrid();
        return;
      }
      if (activeTab.value === "pixel" && data.format === "ucode-pixel-animation-v1") {
        const restored = PixelAnimation.deserialize(data);
        const { w, h } = pixelCell.value;
        if (data.width !== w || data.height !== h) throw new Error(`Pixel document is ${data.width}×${data.height}; this editor is ${w}×${h}`);
        pixelAnimation = restored;
        const frame = restored.current();
        pixelEditor = new PixelEditor(frame.pixels, w, h);
        pixelFrameTick.value++;
        renderPixelBuffer();
        return;
      }
      if (activeTab.value === "layer" && data.format === "ucode-layer-project-v1") {
        const restored = deserializeLayerProject(data);
        layerComposer = restored.composer;
        selectedComposedLayerId.value = restored.selectedLayerId;
        resetComposedLayerHistory();
        renderComposedLayers();
        return;
      }
      if (data.format !== "ucode-grid-v1" || !data.cells) return;
      if (activeTab.value === "grid") {
        const cols = Math.max(4, Math.min(256, Number(data.cols) || 40));
        const rows = Math.max(4, Math.min(256, Number(data.rows) || 25));
        const imported = createBuffer(cols, rows);
        for (let row = 0; row < rows; row++) for (let col = 0; col < cols; col++) {
          const src = data.cells[row]?.[col];
          if (src) {
            const cell: GridAssetCell = { char: src.c || " ", fg: src.f ?? 7, bg: src.b ?? 0 };
            if (typeof src.asset === "string") cell.assetId = src.asset;
            if (src.mosaic === true) cell.mosaic = true;
            const { w, h } = src.span ?? {};
            if (Number.isInteger(w) && Number.isInteger(h) && w > 0 && h > 0) {
              stampBuffer(imported, col, row, { w, h }, cell);
            } else if (cell.char !== " " || cell.bg !== 0) {
              stampBuffer(imported, col, row, singleCell, cell);
            } else {
              imported[row][col] = cell;
            }
          }
        }
        LAYER_COLS = cols;
        LAYER_ROWS = rows;
        layerCols.value = cols;
        layerRows.value = rows;
        resetGridDocument(imported, true);
        gridInitialized = true;
        destroyGridEditor();
        nextTick(() => initGridEditor());
        return;
      }
      const isPixel = activeTab.value === "pixel";
      const isGridLayer = false;
      const target = isPixel
        ? pixelBuffer
        : isGridLayer
          ? layerBuffer
          : activeCanvas?.buffer || null;
      if (!target) return;
      const cols = Math.min(data.cols, target[0]?.length || 40);
      const rows = Math.min(data.rows, target.length);
      for (let r = 0; r < rows; r++) {
        for (let c = 0; c < cols; c++) {
          const src = data.cells[r]?.[c];
          if (src)
            target[r][c] = {
              char: src.c || " ",
              fg: src.f ?? 7,
              bg: src.b ?? 0,
            };
        }
      }
      if (isPixel) {
        pixelEditor = new PixelEditor(gridBufferToPixelBuffer(pixelBuffer));
        renderPixelBuffer();
      } else if (isGridLayer) {
        layerBuffer = cloneBuffer(layerBuffer);
        renderLayerBuffer();
      } else if (activeCanvas) {
        activeCanvas.setBuffer(cloneBuffer(target));
      }
    } catch (err) {
      console.error("Import failed:", err);
    }
  };
  reader.readAsText(file);
  (e.target as HTMLInputElement).value = "";
}

/* ─── Teletext Tab ────────────────────────────────────────────────── */
function linkedTeletextPage(value: unknown): number | null {
  return typeof value === "string" && /^[1-8][0-9]{2}$/.test(value) ? Number(value) : null;
}

const teletextReader = ref(createTeletextReaderState(linkedTeletextPage(route.query.page) ?? 100));
const sonicTeletextProvider = ref<TeletextPageProvider | null>(null);
const sonicCatalogueState = ref<"idle" | "loading" | "ready" | "unavailable">("idle");

function isSonicCataloguePage(page: number) {
  return page >= 600 && page <= 609;
}

async function loadSonicTeletextCatalogue() {
  if (sonicCatalogueState.value === "loading" || sonicCatalogueState.value === "ready") return;
  sonicCatalogueState.value = "loading";
  renderTeletextPage();
  try {
    const response = await fetch(`${UCORE_API}/api/runtime/sonic/catalogue`, {
      signal: AbortSignal.timeout(20000),
    });
    if (!response.ok) throw new Error("Sonic catalogue unavailable");
    const catalogue = await response.json() as LibrarySnapshot;
    if (catalogue.schema !== "ucode-library/1" || !Array.isArray(catalogue.titles)) {
      throw new Error("Unsupported Sonic catalogue");
    }
    sonicTeletextProvider.value = new TeletextPageProvider(undefined, undefined, catalogue);
    sonicCatalogueState.value = "ready";
  } catch {
    sonicCatalogueState.value = "unavailable";
  }
  if (activeTab.value === "teletext" && isSonicCataloguePage(teletextPage.value)) renderTeletextPage();
}

const teletextShowControls = ref(false);
const teletextShowKeypad = ref(false);
const teletextPage = computed({
  get: () => teletextReader.value.page,
  set: (page: number) => {
    teletextReader.value = { ...teletextReader.value, page };
  },
});
let teletextRegions: GridRegion[] = [];
const teletextSpreadMedia = window.matchMedia("(min-width: 900px)");
const teletextFourPageMedia = window.matchMedia("(min-width: 1280px) and (min-height: 900px)");
function updateTeletextSpread(): void {
  if (activeTab.value === "teletext") renderTeletextPage();
}
const teletextFocusedRegionId = ref<string | null>(null);
let teletextPointerStart: { x: number; y: number } | null = null;
let teletextClockTimer: number | null = null;
const teletextOnline = ref(typeof navigator === "undefined" || navigator.onLine);
const teletextImageInput = ref<HTMLInputElement>();
type TeletextMode = "reader" | "graphics";
type TeletextGraphicsTool =
  | "paint"
  | "erase"
  | "line"
  | "rectangle"
  | "fill"
  | "select"
  | "stamp";
const TELETEXT_GRAPHICS_TOOLS: TeletextGraphicsTool[] = [
  "paint",
  "erase",
  "line",
  "rectangle",
  "fill",
  "select",
  "stamp",
];
const teletextMode = ref<TeletextMode>("reader");
const teletextGraphicsTool = ref<TeletextGraphicsTool>("paint");
const teletextGraphicsColour = ref(6);
let teletextGraphicsBuffer: GridBuffer | null = null;
let teletextGraphicsEditor: GridEditor | null = null;
let teletextGraphicsWorkingBuffer: GridBuffer | null = null;
let teletextGraphicsStart: MosaicPoint | null = null;
const teletextGraphicsSelection = ref<MosaicRect | null>(null);
let teletextGraphicsClipboard: MosaicStamp | null = null;
const teletextNamedStamps = ref<NamedMosaicStamp[]>([
  ...BUILTIN_MOSAIC_STAMPS.map((stamp) => ({ ...stamp, pixels: [...stamp.pixels] })),
]);
const teletextSelectedStampId = ref<string | null>(null);
let teletextCustomStampCount = 0;
const teletextGraphicsHistoryTick = ref(0);
const teletextGraphicsCanUndo = computed(() => {
  void teletextGraphicsHistoryTick.value;
  return teletextGraphicsEditor?.canUndo ?? false;
});
const teletextGraphicsCanRedo = computed(() => {
  void teletextGraphicsHistoryTick.value;
  return teletextGraphicsEditor?.canRedo ?? false;
});

// Note: TELETEXT_FASTEXT, VaultDoc, VaultLibrary, PUBLIC_LIBRARY_DEFS,
// DOCS_PER_LIST_PAGE, MAX_DOCS_PER_LIBRARY, DOC_PAGE_OFFSET, DOC_SCREEN_LINES
// are imported from @/grid-core/teletext.

const vaultLibraries = ref<VaultLibrary[]>([]);
const vaultLoaded = ref(false);
const vaultError = ref<string | null>(null);
/** path → full file content, cached after first read. */
const vaultDocCache = new Map<string, string>();

/** Library that owns a given page number (by hundred-block). */
const currentTeletextLibrary = (page: number): VaultLibrary | undefined =>
  gridcoreLibraryForPage(page, vaultLibraries.value);

/** Rotating subpage index (0-based) within the current page. */
const teletextSubpage = computed({
  get: () => teletextReader.value.subpage,
  set: (subpage: number) => {
    teletextReader.value = { ...teletextReader.value, subpage };
  },
});
/** Tick counter for subpage auto-rotation. */
let teletextTick = 0;

const currentDocScreens = (doc: VaultDoc): string[][] =>
  docScreens(doc, vaultDocCache);

/** Fetch one library source's document list. */
async function fetchVaultSource(source: string): Promise<VaultDoc[]> {
  const res = await fetch(
    `${UCORE_API}/api/library/search?q=*&source=${encodeURIComponent(source)}&limit=400`,
  );
  return readLibrarySearchResponse(res, source);
}

/** Fetch the published vault index and group docs into libraries. */
async function loadVaultContent(): Promise<void> {
  vaultLoaded.value = false;
  teletextReader.value = setTeletextStatus(
    teletextReader.value,
    teletextOnline.value ? "loading" : "offline",
    teletextOnline.value ? "Loading published content" : "Network unavailable",
  );
  renderTeletextPage();
  if (!teletextOnline.value) {
    vaultError.value = "offline";
    vaultLoaded.value = true;
    renderTeletextPage();
    return;
  }
  try {
    const sources = new Set(PUBLIC_LIBRARY_DEFS.map((def) => def.source));
    const fetched = new Map<string, VaultDoc[]>();
    await Promise.all(
      Array.from(sources).map(async (source) => {
        fetched.set(source, await fetchVaultSource(source));
      }),
    );
    vaultLibraries.value = buildTeletextLibraries(fetched);
    vaultDocCache.clear();
    await fetchDocContentForPage(teletextPage.value);
    vaultError.value = null;
    teletextReader.value = setTeletextStatus(teletextReader.value, "ready");
  } catch (e) {
    vaultError.value = e instanceof Error ? e.message : String(e);
    teletextReader.value = setTeletextStatus(
      teletextReader.value,
      "error",
      vaultError.value,
    );
  } finally {
    vaultLoaded.value = true;
  }
  renderTeletextPage();
}

function updateTeletextConnectivity(): void {
  teletextOnline.value = navigator.onLine;
  if (!teletextOnline.value) {
    teletextReader.value = setTeletextStatus(
      teletextReader.value,
      "offline",
      "Network unavailable",
    );
    renderTeletextPage();
  } else if (teletextReader.value.status === "offline") {
    void loadVaultContent();
  }
}

/** Ceefax-style clock: `Mon 16 Aug 21:00/12`. */
function ceefaxClock(): string {
  const d = new Date();
  const days = ["Sun", "Mon", "Tue", "Wed", "Thu", "Fri", "Sat"];
  const months = [
    "Jan",
    "Feb",
    "Mar",
    "Apr",
    "May",
    "Jun",
    "Jul",
    "Aug",
    "Sep",
    "Oct",
    "Nov",
    "Dec",
  ];
  const dd = String(d.getDate()).padStart(2, " ");
  const hh = String(d.getHours()).padStart(2, "0");
  const mm = String(d.getMinutes()).padStart(2, "0");
  const ss = String(d.getSeconds()).padStart(2, "0");
  return `${days[d.getDay()]} ${dd} ${months[d.getMonth()]} ${hh}:${mm}/${ss}`;
}

/** Write a double-height string: top half in row y, bottom half in row y+1. */
function writeDoubleHeight(
  buf: GridBuffer,
  x: number,
  y: number,
  text: string,
  fg: number,
  bg: number,
): void {
  const cols = buf[0]?.length ?? 0;
  for (let i = 0; i < text.length && x + i < cols; i++) {
    if (y >= 0 && y < buf.length)
      buf[y][x + i] = { char: text[i], fg, bg, dh: "top" };
    if (y + 1 >= 0 && y + 1 < buf.length)
      buf[y + 1][x + i] = { char: text[i], fg, bg, dh: "bottom" };
  }
}

/** Write a full-width horizontal rule of mosaic blocks (▀ upper-half). */
function writeMosaicRule(buf: GridBuffer, y: number, color: number): void {
  const cols = buf[0]?.length ?? 0;
  if (y < 0 || y >= buf.length) return;
  for (let c = 0; c < cols; c++) {
    buf[y][c] = { char: "\u2580", fg: color, bg: 0, mosaic: true };
  }
}

/** Write a full-width separated-graphics bar (top-row sextant blocks). */
function writeSeparatedBar(buf: GridBuffer, y: number, color: number): void {
  const cols = buf[0]?.length ?? 0;
  if (y < 0 || y >= buf.length) return;
  for (let c = 0; c < cols; c++) {
    buf[y][c] = { char: patternToChar(3), fg: color, bg: 0, mosaic: true };
  }
}

/** Draw a boxed double-height title using 2×3 sextant edges. */
function writeBoxedDoubleHeightTitle(
  buf: GridBuffer,
  title: string,
  colour: number,
): void {
  const c = buf[0]?.length ?? 0;
  const t = title.slice(0, 18);
  const innerW = Math.max(t.length + 2, 4); // title + left/right border
  const x = Math.max(0, Math.floor((c - innerW) / 2));
  const set = (row: number, col: number, pattern: number): void => {
    if (row >= 0 && row < buf.length && col >= 0 && col < c) {
      buf[row][col] = {
        char: patternToChar(pattern),
        fg: colour,
        bg: 0,
        mosaic: true,
      };
    }
  };
  // Top border + corners.
  set(2, x, 23);
  for (let i = 1; i < innerW - 1; i++) set(2, x + i, 3);
  set(2, x + innerW - 1, 43);
  // Left/right walls (rows 3-4).
  set(3, x, 21);
  set(4, x, 21);
  set(3, x + innerW - 1, 42);
  set(4, x + innerW - 1, 42);
  // Bottom border + corners.
  set(5, x, 53);
  for (let i = 1; i < innerW - 1; i++) set(5, x + i, 48);
  set(5, x + innerW - 1, 58);
  // Double-height title inside (yellow).
  for (let i = 0; i < t.length; i++) {
    const col = x + 1 + i;
    buf[3][col] = { char: t[i], fg: 3, bg: 0, dh: "top" };
    buf[4][col] = { char: t[i], fg: 3, bg: 0, dh: "bottom" };
  }
}

interface TeletextPage {
  title: string;
  lines: string[];
  /** Show a flashing NEWFLASH banner below the header. */
  flash?: boolean;
  /** Section accent colour (palette index) for the title box + bar. */
  colour?: number;
  /** Number of rotating subpages (multi-screen content); 1 = single. */
  subpages?: number;
}

/** Wrap prose to a fixed column width. */
function wrapText(text: string, width: number): string[] {
  const out: string[] = [];
  for (const raw of text.split("\n")) {
    const line = raw.replace(/\s+/g, " ").trim();
    if (!line) {
      out.push("");
      continue;
    }
    let rest = line;
    while (rest.length > width) {
      const cut = rest.lastIndexOf(" ", width);
      const at = cut < 1 ? width : cut;
      out.push(rest.slice(0, at).trimEnd());
      rest = rest.slice(at).trimStart();
    }
    if (rest) out.push(rest);
  }
  return out;
}

/** Main index — libraries from the public vault + static pages. */
function mainIndexPage(): TeletextPage {
  const libs = vaultLibraries.value;
  if (!vaultLoaded.value) {
    return {
      title: "uCode",
      colour: 6,
      lines: ["", "  Loading published content...", "  (vault index)"],
    };
  }
  if (vaultError.value) {
    return {
      title: "uCode",
      colour: 1,
      lines: [
        "",
        `  Vault unavailable: ${vaultError.value.slice(0, 30)}`,
        "",
        "  NEWS ............... 101",
        "  HELP ............... 888",
        "  INDEX .............. 199",
      ],
    };
  }
  const lines: string[] = [
    "  uCODE TELETEXT READER",
    "  Published vault content",
    "",
  ];
  for (const lib of libs) {
    const count = lib.docs.length;
    lines.push(
      `  ${lib.label.toUpperCase()} ${"".padEnd(Math.max(1, 18 - lib.label.length), ".")} ${lib.page}  (${count})`,
    );
  }
  lines.push("");
  lines.push("  NEWS ............... 101");
  lines.push("  HELP ............... 888");
  lines.push("  INDEX .............. 199");
  lines.push("");
  lines.push("  Type 0-9 for page number");
  lines.push("  F1-F4 fastext shortcuts");
  return { title: "uCode", colour: 6, lines };
}

/** A library's doc list (paginated). */
function docListPage(lib: VaultLibrary, listIdx: number): TeletextPage {
  const docs = lib.docs;
  if (!vaultLoaded.value) {
    return {
      title: lib.label,
      colour: lib.colour,
      lines: ["", "  Loading published content..."],
    };
  }
  const start = listIdx * DOCS_PER_LIST_PAGE;
  const pageDocs = docs.slice(start, start + DOCS_PER_LIST_PAGE);
  const lines: string[] = [
    `  ${lib.label.toUpperCase()} (${docs.length} docs)`,
    "",
  ];
  if (pageDocs.length === 0) {
    lines.push("  No documents indexed yet.");
    lines.push("  Add files under the Public");
    lines.push("  vault and rebuild the index.");
  } else {
    pageDocs.forEach((doc, i) => {
      const readPage = lib.page + DOC_PAGE_OFFSET + start + i;
      lines.push(
        `  ${String(readPage).padStart(3, " ")}  ${docTitle(doc).slice(0, 29)}`,
      );
      lines.push(`       ${doc.preview.slice(0, 32)}`);
    });
  }
  const nextStart = start + DOCS_PER_LIST_PAGE;
  if (nextStart < docs.length) {
    lines.push("");
    lines.push(`  MORE ............... ${lib.page + 1 + listIdx + 1}`);
  }
  return { title: lib.label, colour: lib.colour, lines };
}

/** A single document rendered as a Ceefax page (rotating subpages). */
function docContentPage(lib: VaultLibrary, docIdx: number): TeletextPage {
  const doc = lib.docs[docIdx];
  if (!doc) {
    return {
      title: "P??",
      colour: lib.colour,
      lines: ["  Document not found."],
    };
  }
  const screens = docScreens(doc);
  const total = screens.length;
  const screen = Math.min(teletextSubpage.value, total - 1);
  const lines: string[] = [
    `  ${docTitle(doc).slice(0, 36)}`,
    `  ${doc.filename.slice(0, 36)}`,
    "",
  ];
  for (const line of screens[screen]) lines.push(`  ${line.slice(0, 38)}`);
  lines.push("");
  lines.push(`  Back: ${lib.page}  ·  ESC to go back`);
  return {
    title: docTitle(doc).slice(0, 14),
    colour: lib.colour,
    lines,
    subpages: total,
  };
}

function newsPage(): TeletextPage {
  return {
    title: "NEWS",
    flash: true,
    colour: 2,
    lines: [
      "  Teletext reader wired to the",
      "  public vault index.",
      "",
      "  DOCUMENTATION ....... 200",
      "  GLOBAL KNOWLEDGE .... 300",
      "  LEARNING ............ 400",
      "",
      "  Type a 3-digit page number",
      "  to browse published content.",
    ],
  };
}

function subIndexPage(): TeletextPage {
  return {
    title: "INDEX",
    colour: 3,
    lines: [
      "  100  Main Index",
      "  101  News Headlines",
      "  200  Documentation",
      "  300  Global Knowledge",
      "  400  Learning",
      "  888  Help and About",
    ],
  };
}

function helpPage(): TeletextPage {
  return {
    title: "HELP",
    colour: 4,
    lines: [
      "  Number keys 0-9 navigate",
      "  F1-F4 fastext shortcuts",
      "  ESC or B goes back",
      "",
      "  uCode GridCore teletext",
      "  reader with G0 rendering",
      "",
      "  Content from the public",
      "  vault (published docs).",
    ],
  };
}

function teletextContent(page: number): TeletextPage {
  const lib = currentTeletextLibrary(page);
  if (lib) {
    const docIdx = page - lib.page - DOC_PAGE_OFFSET;
    if (docIdx >= 0 && docIdx < lib.docs.length) {
      return docContentPage(lib, docIdx);
    }
    const listIdx = page - lib.page - 1;
    if (listIdx >= 0) return docListPage(lib, listIdx);
    return docListPage(lib, 0);
  }

  switch (page) {
    case 100:
      return mainIndexPage();
    case 101:
      return newsPage();
    case 199:
      return subIndexPage();
    case 888:
      return helpPage();
    default:
      return {
        title: `P${page}`,
        colour: 6,
        lines: ["  Press 100 for Main Index", "  Press 199 for Full Index"],
      };
  }
}

function applyTeletextBuffer(buffer: GridBuffer): void {
  if (!activeCanvas) return;
  const columns = String(buffer[0]?.length ?? tabConfigs.teletext.cols);
  if (activeCanvas.getAttribute("cols") !== columns) {
    activeCanvas.setAttribute("cols", columns);
  }
  const rows = String(buffer.length);
  if (activeCanvas.getAttribute("rows") !== rows) {
    activeCanvas.setAttribute("rows", rows);
  }
  activeCanvas.setBuffer(buffer);
}

function renderTeletextPage() {
  if (!activeCanvas) return;
  const cfg = tabConfigs.teletext;
  const c = cfg.cols;
  const r = cfg.rows;
  if (teletextMode.value === "graphics") {
    if (!teletextGraphicsEditor) {
      teletextGraphicsEditor = new GridEditor(createBuffer(c, r));
    }
    if (!teletextGraphicsBuffer) teletextGraphicsBuffer = teletextGraphicsEditor.buffer;
    const display = cloneBuffer(teletextGraphicsBuffer);
    const selection = teletextGraphicsSelection.value;
    if (selection) {
      const left = Math.floor(selection.x / 2);
      const right = Math.floor((selection.x + selection.width - 1) / 2);
      const top = Math.floor(selection.y / 3);
      const bottom = Math.floor((selection.y + selection.height - 1) / 3);
      for (let row = top; row <= bottom; row++) {
        for (let col = left; col <= right; col++) {
          const cell = display[row]?.[col];
          if (cell) display[row][col] = { ...cell, fg: cell.bg, bg: cell.fg, bold: true };
        }
      }
    }
    applyTeletextBuffer(display);
    gridContainer.value?.setAttribute(
      "aria-label",
      `Teletext graphics editor, ${teletextGraphicsTool.value} tool`,
    );
    return;
  }
  const page = teletextPage.value;
  const clock = gridcoreCeefaxClock();
  const detail = nmsReferenceDetail(page);
  if (page === NMS_INDEX_PAGE || detail) {
    renderNmsReference(page, detail, clock);
    return;
  }

  const fourPages = teletextFourPageMedia.matches;
  const spread = teletextSpreadMedia.matches;
  const section = currentTeletextLibrary(page)?.page ?? 100;
  const numbers = [...new Set([page, section, 100, 200, 300, 400])]
    .slice(0, fourPages ? 4 : spread ? 2 : 1);
  const panes = numbers.map((number, index) => renderVaultTeletextPane(number, clock, index === 0));
  const label = panes.map((pane, index) => `${numbers[index]}: ${pane.pageTitle}`).join("; ");
  const layout = fourPages ? "four-page grid" : spread ? "spread" : "page";
  applyTeletextPanes(panes, spread ? 2 : 1, `Teletext ${layout} ${label}`);
}

function renderVaultTeletextPane(page: number, clock: string, primary: boolean) {
  const { cols: c, rows: r } = tabConfigs.teletext;
  const subpage = primary ? teletextSubpage.value : 0;
  const libraryPage = isSonicCataloguePage(page);
  const sonicPage = libraryPage ? sonicTeletextProvider.value?.resolvePage(page) : undefined;
  const content = libraryPage ? {
    title: sonicPage?.title ?? "Software Library",
    colour: 6,
    lines: sonicPage?.content ?? [
      sonicCatalogueState.value === "unavailable" ? "  Sonic catalogue unavailable" : "  Loading Sonic catalogue",
      ...(page === 600 ? [] : ["  Software Library ........ 600"]),
      "  Main index .............. 100",
    ],
  } : gridcoreTeletextContent(page, {
    vaultLibraries: vaultLibraries.value,
    vaultLoaded: vaultLoaded.value,
    vaultError: vaultError.value,
    vaultDocCache,
    teletextSubpage: subpage,
  });
  if (page === 100) {
    content.lines = [...content.lines, "  Software Library ........ 600", "  NMS REFERENCE ....... 700"];
  }
  const regions = teletextReaderRegions(
    content.lines,
    c,
    r,
    TELETEXT_FASTEXT,
  );
  let buf = renderReaderTeletextPage(page, { ...content, composition: undefined }, {
    cols: c,
    rows: r,
    clock,
    subpage,
  });

  // The original compositions reserved a second panel to the right of the
  // text. Place their artwork below the copy on a single Teletext page.
  if (content.composition === "data") {
    drawTeletextBarChart(buf, 16, 21, [3, 7, 5, 9, 6, 11, 8], 7);
  } else if (content.composition === "map") {
    const island = BUILTIN_MOSAIC_STAMPS.find(stamp => stamp.id === "island");
    if (island) stampMosaic(buf, { x: 34, y: 44 }, island, { colour: 6 });
    drawMosaicLine(buf, { x: 12, y: 60 }, { x: 67, y: 43 }, { colour: 3 });
    drawMosaicLine(buf, { x: 30, y: 64 }, { x: 70, y: 57 }, { colour: 2 });
  } else if (content.composition === "graphics") {
    BUILTIN_MOSAIC_STAMPS.forEach((stamp, index) => {
      stampMosaic(buf, { x: 8 + index * 14, y: 45 }, stamp, { colour: [2, 3, 6, 4][index] });
    });
  }

  const lib = currentTeletextLibrary(page);
  const document = lib?.docs[page - lib.page - DOC_PAGE_OFFSET];
  const pageTitle = document ? docTitle(document) : content.title;
  const shortClock = clock.trim().split(/\s+/).at(-1) ?? "";
  const headerWidth = c - shortClock.length - 3;
  const header = `P${page} ${pageTitle.toUpperCase()}`;
  buf = writeString(buf, 0, 0, ` ${header.slice(0, headerWidth).padEnd(headerWidth)} ${shortClock} `, 7, 4, true);
  buf = writeString(buf, 6, r - 1, "uCODE", 7, 4);

  // Row r-1 — status bar (blue): page, channel, subpage, clock.
  const subpages = content.subpages ?? 1;
  const entryLabel = primary ? teletextEntryLabel(teletextReader.value) : "";
  const stateLabel = !primary ? "" :
    teletextReader.value.status === "loading"
      ? "LOADING"
      : teletextReader.value.status === "offline"
        ? "OFFLINE"
        : teletextReader.value.status === "error"
          ? "RETRY R"
          : "";
  const subLabel =
    entryLabel ||
    (subpages > 1
      ? `${subpage + 1}/${subpages}`
      : stateLabel || `P${page}`);
  buf = writeString(buf, 12, r - 1, subLabel, 7, 4);

  return { grid: buf, regions, pageTitle };
}

function applyTeletextPanes(
  panes: { grid: GridBuffer; regions: GridRegion[] }[],
  paneColumns: number,
  label: string,
): void {
  const { cols, rows } = tabConfigs.teletext;
  const cellWidth = registerDotsW(TALL_CELL);
  const cellHeight = registerDotsH(TALL_CELL);
  teletextRegions = panes.flatMap(({ regions }, pane) => regions.map(region => ({
    ...region,
    id: `pane-${pane}-${region.id}`,
    bounds: {
      ...region.bounds,
      x: region.bounds.x + (pane % paneColumns) * cols * cellWidth,
      y: region.bounds.y + Math.floor(pane / paneColumns) * rows * cellHeight,
    },
    focusOrder: pane * 200 + (region.focusOrder ?? 0),
  })));
  const buffer: GridBuffer = [];
  for (let first = 0; first < panes.length; first += paneColumns) {
    const row = panes.slice(first, first + paneColumns);
    buffer.push(...row[0].grid.map((_, index) => row.flatMap(pane => pane.grid[index])));
  }

  const focused = teletextRegions.find(region => region.id === teletextFocusedRegionId.value);
  if (focused) {
    const { x, y, width, height } = focused.bounds;
    for (let row = y / cellHeight; row < (y + height) / cellHeight; row++) {
      for (let col = x / cellWidth; col < (x + width) / cellWidth; col++) {
        const cell = buffer[row]?.[col];
        if (cell) buffer[row][col] = { ...cell, fg: cell.bg, bg: cell.fg, bold: true };
      }
    }
  }
  gridContainer.value?.setAttribute("aria-label", focused ? `${label}, ${focused.label}` : label);
  applyTeletextBuffer(buffer);
}

function renderNmsReference(
  page: number,
  detail: ReturnType<typeof nmsReferenceDetail>,
  clock: string,
): void {
  const { cols, rows } = tabConfigs.teletext;
  const paneColumns = teletextSpreadMedia.matches ? 2 : 1;
  const fourPages = teletextFourPageMedia.matches;
  const fallbackPage = NMS_INDEX_PAGE + 1;
  const displayedDetail = detail ?? nmsReferenceDetail(fallbackPage);
  const panes = paneColumns === 2 && displayedDetail
    ? [{ page: NMS_INDEX_PAGE, content: nmsReferenceIndex }, { page: detail ? page : fallbackPage, content: displayedDetail }]
    : [{ page, content: detail ?? nmsReferenceIndex }];
  if (fourPages) {
    const selected = panes[1].page;
    for (let number = fallbackPage; number <= NMS_INDEX_PAGE + 4 && panes.length < 4; number++) {
      const content = nmsReferenceDetail(number);
      if (number !== selected && content) panes.push({ page: number, content });
    }
  }
  const rendered = panes.map(({ page: number, content }, pane) => {
    // Keep numeric metadata inert. Only numbered navigation rows are links.
    const links = content.lines.map(line => /^\s+(?:100|70[0-4])\s{2}/.test(line) ? line : "");
    const regions = teletextReaderRegions(links, cols, rows, []);
    let grid = renderReaderTeletextPage(number, content, { cols, rows });
    const heading = ` P${number} ${content.title}`;
    const time = clock.trim().split(/\s+/).at(-1) ?? "";
    grid = writeString(grid, 0, 0, heading.padEnd(cols - time.length - 1) + time + " ", 7, 4, true);
    grid = writeString(grid, 0, rows - 2, "".padEnd(cols), 7, 0);
    grid = writeString(grid, 6, rows - 1, " NMS ", 7, 4);
    for (const region of regions) {
      if (paneColumns !== 2 || pane !== 0 || region.action.type !== "page" ||
          region.action.page !== panes[1].page) continue;
      const row = region.bounds.y / registerDotsH(TALL_CELL);
      grid[row] = grid[row].map(cell => ({ ...cell, fg: 0, bg: 6, bold: true }));
    }
    return { grid, regions };
  });
  const label = panes.map(pane => `${pane.page}: ${pane.content.title}`).join("; ");
  const layout = fourPages ? "four-page grid" : paneColumns === 2 ? "spread" : "page";
  applyTeletextPanes(rendered, paneColumns, `Teletext ${layout} ${label}`);
}

function toggleTeletextControls(): void {
  teletextShowControls.value = !teletextShowControls.value;
  if (!teletextShowControls.value) teletextShowKeypad.value = false;
}

function setTeletextMode(mode: TeletextMode): void {
  teletextMode.value = mode;
  teletextFocusedRegionId.value = null;
  renderTeletextPage();
}

function clearTeletextGraphic(): void {
  const cfg = tabConfigs.teletext;
  if (!teletextGraphicsEditor) {
    teletextGraphicsEditor = new GridEditor(createBuffer(cfg.cols, cfg.rows));
  } else {
    teletextGraphicsEditor.replace(createBuffer(cfg.cols, cfg.rows));
  }
  teletextGraphicsBuffer = teletextGraphicsEditor.buffer;
  teletextGraphicsSelection.value = null;
  teletextGraphicsHistoryTick.value++;
  renderTeletextPage();
}

function copyTeletextGraphicSelection(): void {
  if (!teletextGraphicsSelection.value || !teletextGraphicsBuffer) return;
  teletextGraphicsClipboard = extractMosaicStamp(
    teletextGraphicsBuffer,
    teletextGraphicsSelection.value,
  );
  teletextSelectedStampId.value = null;
  teletextGraphicsTool.value = "stamp";
}

function saveTeletextGraphicStamp(): void {
  if (!teletextGraphicsSelection.value || !teletextGraphicsBuffer) return;
  const stamp = extractMosaicStamp(
    teletextGraphicsBuffer,
    teletextGraphicsSelection.value,
  );
  teletextCustomStampCount++;
  const named = nameMosaicStamp(
    stamp,
    `custom-${teletextCustomStampCount}`,
    `Stamp ${teletextCustomStampCount}`,
  );
  teletextNamedStamps.value.push(named);
  teletextGraphicsClipboard = named;
  teletextSelectedStampId.value = named.id;
  teletextGraphicsTool.value = "stamp";
}

function selectTeletextGraphicStamp(id: string): void {
  const stamp = teletextNamedStamps.value.find((item) => item.id === id);
  if (!stamp) return;
  teletextGraphicsClipboard = stamp;
  teletextSelectedStampId.value = id;
  teletextGraphicsTool.value = "stamp";
}

function cutTeletextGraphicSelection(): void {
  if (!teletextGraphicsSelection.value || !teletextGraphicsEditor) return;
  copyTeletextGraphicSelection();
  const next = teletextGraphicsEditor.buffer;
  clearMosaicRect(
    next,
    teletextGraphicsSelection.value,
    teletextGraphicsColour.value,
  );
  teletextGraphicsEditor.replace(next);
  teletextGraphicsBuffer = teletextGraphicsEditor.buffer;
  teletextGraphicsSelection.value = null;
  teletextGraphicsHistoryTick.value++;
  renderTeletextPage();
}

function undoTeletextGraphic(): void {
  teletextGraphicsEditor?.undo();
  if (teletextGraphicsEditor) teletextGraphicsBuffer = teletextGraphicsEditor.buffer;
  teletextGraphicsHistoryTick.value++;
  renderTeletextPage();
}

function redoTeletextGraphic(): void {
  teletextGraphicsEditor?.redo();
  if (teletextGraphicsEditor) teletextGraphicsBuffer = teletextGraphicsEditor.buffer;
  teletextGraphicsHistoryTick.value++;
  renderTeletextPage();
}

function triggerTeletextImageImport(): void {
  teletextImageInput.value?.click();
}

async function importTeletextImage(event: Event): Promise<void> {
  const input = event.target as HTMLInputElement;
  const file = input.files?.[0];
  input.value = "";
  if (!file) return;

  const bitmap = await createImageBitmap(file);
  try {
    const source = document.createElement("canvas");
    source.width = bitmap.width;
    source.height = bitmap.height;
    const context = source.getContext("2d", { willReadFrequently: true });
    if (!context) return;
    context.drawImage(bitmap, 0, 0);
    const image = context.getImageData(0, 0, bitmap.width, bitmap.height);
    const cfg = tabConfigs.teletext;
    const stamp = imageToMosaicStamp(image, {
      width: cfg.cols * 2,
      height: cfg.rows * 3,
    });
    if (!teletextGraphicsEditor) {
      teletextGraphicsEditor = new GridEditor(createBuffer(cfg.cols, cfg.rows));
    }
    const next = teletextGraphicsEditor.buffer;
    stampMosaic(next, { x: 0, y: 0 }, stamp, {
      colour: teletextGraphicsColour.value,
    });
    teletextGraphicsEditor.replace(next);
    teletextGraphicsBuffer = teletextGraphicsEditor.buffer;
    teletextGraphicsHistoryTick.value++;
    renderTeletextPage();
  } finally {
    bitmap.close();
  }
}

function teletextMosaicPoint(event: PointerEvent): MosaicPoint | null {
  if (!activeCanvas) return null;
  const rect = activeCanvas.getBoundingClientRect();
  if (!rect.width || !rect.height) return null;
  const cfg = tabConfigs.teletext;
  return {
    x: Math.floor(((event.clientX - rect.left) / rect.width) * cfg.cols * 2),
    y: Math.floor(((event.clientY - rect.top) / rect.height) * cfg.rows * 3),
  };
}

function applyTeletextGraphicsTool(from: MosaicPoint, to: MosaicPoint): void {
  const target = teletextGraphicsWorkingBuffer ?? teletextGraphicsBuffer;
  if (!target) return;
  const options = {
    colour: teletextGraphicsColour.value,
    erase: teletextGraphicsTool.value === "erase",
  };
  if (teletextGraphicsTool.value === "line") {
    drawMosaicLine(target, from, to, options);
  } else if (teletextGraphicsTool.value === "rectangle") {
    drawMosaicRectangle(target, from, to, options);
  } else if (teletextGraphicsTool.value === "fill") {
    fillMosaicRegion(target, to, options);
  } else if (teletextGraphicsTool.value === "stamp") {
    if (teletextGraphicsClipboard) {
      stampMosaic(target, to, teletextGraphicsClipboard, options);
    }
  } else {
    drawMosaicLine(target, from, to, options);
  }
  teletextGraphicsBuffer = target;
  renderTeletextPage();
}

function commitTeletextGraphicsStroke(): void {
  if (!teletextGraphicsWorkingBuffer || !teletextGraphicsEditor) return;
  teletextGraphicsEditor.replace(teletextGraphicsWorkingBuffer);
  teletextGraphicsBuffer = teletextGraphicsEditor.buffer;
  teletextGraphicsWorkingBuffer = null;
  teletextGraphicsHistoryTick.value++;
  renderTeletextPage();
}

watch(() => route.query.page, value => {
  if (activeTab.value !== "teletext") return;
  const page = linkedTeletextPage(value);
  if (page === null) return;
  if (page !== teletextPage.value) void teletextNavigate(page);
});

function syncTeletextPageUrl(page: number): void {
  if (activeTab.value === "teletext" && route.query.page !== String(page)) {
    void router.replace({ query: { ...route.query, page: String(page) } });
  }
}

async function teletextNavigate(page: number) {
  if (page < 100 || page > 899) return;
  teletextReader.value = navigateTeletext(teletextReader.value, page);
  teletextFocusedRegionId.value = null;
  syncTeletextPageUrl(page);
  teletextTick = 0;
  renderTeletextPage();
  if (isSonicCataloguePage(page)) await loadSonicTeletextCatalogue();
  else await fetchDocContentForPage(page);
}

async function teletextGoBack() {
  const previousPage = teletextReader.value.page;
  teletextReader.value = backTeletext(teletextReader.value);
  if (teletextReader.value.page === previousPage) return;
  teletextFocusedRegionId.value = null;
  syncTeletextPageUrl(teletextReader.value.page);
  teletextTick = 0;
  renderTeletextPage();
  const page = teletextReader.value.page;
  if (isSonicCataloguePage(page)) await loadSonicTeletextCatalogue();
  else await fetchDocContentForPage(page);
}

/** Fetch a doc-content page's full file body (cached, once per path). */
async function fetchDocContentForPage(page: number): Promise<void> {
  const lib = currentTeletextLibrary(page);
  if (!lib) return;
  const docIdx = page - lib.page - DOC_PAGE_OFFSET;
  if (docIdx < 0 || docIdx >= lib.docs.length) return;
  const doc = lib.docs[docIdx];
  if (vaultDocCache.has(doc.path)) return;
  try {
    const res = await fetch(
      `${UCORE_API}/api/library/file?path=${encodeURIComponent(doc.path)}`,
    );
    if (!res.ok) return;
    const data = await res.json();
    if (typeof data.content === "string") {
      vaultDocCache.set(doc.path, data.content);
      if (teletextPage.value === page) renderTeletextPage();
    }
  } catch {
    /* keep the preview */
  }
}

function teletextFastext(index: number) {
  const ft = TELETEXT_FASTEXT[index];
  if (ft) teletextNavigate(ft.page);
}

function dispatchTeletextAction(event: GridActionEvent): void {
  const action = event.action;
  if (action.type === "input" && /^\d$/.test(action.text)) {
    const result = enterTeletextDigit(teletextReader.value, action.text);
    teletextReader.value = result.state;
    renderTeletextPage();
    if (result.requestedPage !== null) void teletextNavigate(result.requestedPage);
  } else if (action.type === "page") {
    const page = action.page ?? teletextPage.value + (action.delta ?? 0);
    void teletextNavigate(page);
  } else if (action.type === "fasttext") {
    teletextFastext(action.index);
  } else if (action.type === "back") {
    void teletextGoBack();
  } else if (action.type === "subpage") {
    teletextStepSubpage(action.delta);
  } else if (action.type === "move") {
    const focused = moveGridRegionFocus(
      teletextRegions,
      teletextFocusedRegionId.value,
      action.direction,
    );
    if (focused) {
      teletextFocusedRegionId.value = focused.id;
      renderTeletextPage();
    }
  } else if (action.type === "activate") {
    const focused = teletextRegions.find(
      (region) => region.id === teletextFocusedRegionId.value,
    );
    if (focused) {
      dispatchTeletextAction({ ...event, action: focused.action });
    }
  } else if (action.type === "input" && /^r$/i.test(action.text)) {
    void loadVaultContent();
  }
}

function enterTeletextKeypadDigit(digit: string): void {
  const completesPageNumber = teletextReader.value.entry.length === 2;
  dispatchTeletextAction({
    action: { type: "input", text: digit },
    source: "pointer",
    timestamp: performance.now(),
  });
  if (completesPageNumber) {
    teletextShowKeypad.value = false;
    teletextShowControls.value = false;
  }
}

function startTeletextClock() {
  stopTeletextClock();
  teletextClockTimer = window.setInterval(() => {
    if (activeTab.value !== "teletext") return;
    teletextTick++;
    // Auto-rotate subpages every ~4s for multi-screen docs (Ceefax-style).
    if (teletextTick % 4 === 0) {
      const lib = currentTeletextLibrary(teletextPage.value);
      if (lib) {
        const docIdx = teletextPage.value - lib.page - DOC_PAGE_OFFSET;
        if (docIdx >= 0 && docIdx < lib.docs.length) {
          const total = currentDocScreens(lib.docs[docIdx]).length;
          if (total > 1) {
            teletextReader.value = stepTeletextSubpage(
              teletextReader.value,
              1,
              total,
            );
          }
        }
      }
    }
    renderTeletextPage();
  }, 1000);
}

function stopTeletextClock() {
  if (teletextClockTimer !== null) {
    clearInterval(teletextClockTimer);
    teletextClockTimer = null;
  }
}

function handleTeletextKeydown(event: KeyboardEvent) {
  if (teletextMode.value === "graphics") {
    if ((event.metaKey || event.ctrlKey) && event.key.toLowerCase() === "z") {
      event.preventDefault();
      if (event.shiftKey) redoTeletextGraphic();
      else undoTeletextGraphic();
      return;
    }
    if ((event.metaKey || event.ctrlKey) && event.key.toLowerCase() === "c") {
      event.preventDefault();
      copyTeletextGraphicSelection();
      return;
    }
    if ((event.metaKey || event.ctrlKey) && event.key.toLowerCase() === "x") {
      event.preventDefault();
      cutTeletextGraphicSelection();
      return;
    }
    if ((event.metaKey || event.ctrlKey) && event.key.toLowerCase() === "v") {
      event.preventDefault();
      if (teletextGraphicsClipboard) teletextGraphicsTool.value = "stamp";
      return;
    }
    const tools: Record<string, TeletextGraphicsTool> = {
      p: "paint",
      e: "erase",
      l: "line",
      r: "rectangle",
      f: "fill",
      s: "select",
      v: "stamp",
    };
    if (event.key === "Escape") {
      event.preventDefault();
      setTeletextMode("reader");
      return;
    }
    const tool = tools[event.key.toLowerCase()];
    if (tool) {
      event.preventDefault();
      teletextGraphicsTool.value = tool;
    }
    return;
  }
  if (/^F[1-4]$/.test(event.key)) {
    event.preventDefault();
    dispatchTeletextAction({
      action: { type: "fasttext", index: Number(event.key.slice(1)) - 1 },
      source: "keyboard",
      timestamp: event.timeStamp,
    });
  } else if (event.key === "b" || event.key === "B") {
    event.preventDefault();
    dispatchTeletextAction({
      action: { type: "back" },
      source: "keyboard",
      timestamp: event.timeStamp,
    });
  } else if (event.key === "." || event.key === "n" || event.key === "N") {
    event.preventDefault();
    dispatchTeletextAction({
      action: { type: "subpage", delta: 1 },
      source: "keyboard",
      timestamp: event.timeStamp,
    });
  } else if (event.key === "," || event.key === "p" || event.key === "P") {
    event.preventDefault();
    dispatchTeletextAction({
      action: { type: "subpage", delta: -1 },
      source: "keyboard",
      timestamp: event.timeStamp,
    });
  } else {
    const action = actionFromKey(event);
    if (action) {
      event.preventDefault();
      dispatchTeletextAction(action);
    }
  }
}

function teletextLatticePoint(event: PointerEvent) {
  if (!activeCanvas) return null;
  const rect = activeCanvas.getBoundingClientRect();
  if (!rect.width || !rect.height) return null;
  const buffer = activeCanvas.buffer;
  return {
    x:
    ((event.clientX - rect.left) / rect.width) *
    (buffer[0]?.length ?? 0) *
    registerDotsW(TALL_CELL),
    y:
    ((event.clientY - rect.top) / rect.height) *
    buffer.length *
    registerDotsH(TALL_CELL),
  };
}

function onSharedPointerStart(event: PointerEvent) {
  if (activeTab.value === "terminal") {
    // Pointer and touch both focus the hidden text capture synchronously so
    // mobile browsers can open their software keyboard from a real gesture.
    terminalInputCapture.value?.focus();
    return;
  }
  if (activeTab.value === "layer") return;
  if (activeTab.value !== "teletext") return;
  if (teletextMode.value === "graphics") {
    const point = teletextMosaicPoint(event);
    if (!point) return;
    if (!teletextGraphicsEditor) {
      const cfg = tabConfigs.teletext;
      teletextGraphicsEditor = new GridEditor(createBuffer(cfg.cols, cfg.rows));
    }
    teletextGraphicsWorkingBuffer = teletextGraphicsEditor.buffer;
    teletextGraphicsBuffer = teletextGraphicsWorkingBuffer;
    teletextGraphicsStart = point;
    activeCanvas?.setPointerCapture?.(event.pointerId);
    if (
      teletextGraphicsTool.value === "paint" ||
      teletextGraphicsTool.value === "erase" ||
      teletextGraphicsTool.value === "fill" ||
      teletextGraphicsTool.value === "stamp"
    ) {
      applyTeletextGraphicsTool(point, point);
    }
    event.preventDefault();
    return;
  }
  teletextPointerStart = { x: event.clientX, y: event.clientY };
}

function onSharedPointerMove(event: PointerEvent) {
  if (activeTab.value === "layer") return;
  if (activeTab.value !== "teletext") return;
  if (teletextMode.value === "graphics") {
    if (!teletextGraphicsStart || !event.buttons) return;
    const point = teletextMosaicPoint(event);
    if (!point) return;
    if (
      teletextGraphicsTool.value === "paint" ||
      teletextGraphicsTool.value === "erase"
    ) {
      applyTeletextGraphicsTool(teletextGraphicsStart, point);
      teletextGraphicsStart = point;
    } else if (teletextGraphicsTool.value === "select") {
      teletextGraphicsSelection.value = mosaicRect(
        teletextGraphicsStart,
        point,
      );
      renderTeletextPage();
    } else if (
      teletextGraphicsTool.value === "line" ||
      teletextGraphicsTool.value === "rectangle"
    ) {
      teletextGraphicsWorkingBuffer = teletextGraphicsEditor?.buffer ?? null;
      applyTeletextGraphicsTool(teletextGraphicsStart, point);
    }
    event.preventDefault();
    return;
  }
  if (event.pointerType === "touch") return;
  const point = teletextLatticePoint(event);
  if (!point) return;
  const focused = hitTestGridRegions(teletextRegions, point);
  const nextId = focused?.id ?? null;
  if (teletextFocusedRegionId.value !== nextId) {
    teletextFocusedRegionId.value = nextId;
    renderTeletextPage();
  }
}

function onSharedPointerActivate(event: PointerEvent) {
  if (activeTab.value === "layer") return;
  if (activeTab.value !== "teletext" || !activeCanvas) return;
  if (teletextMode.value === "graphics") {
    const point = teletextMosaicPoint(event);
    if (
      point &&
      teletextGraphicsStart &&
      teletextGraphicsTool.value === "select"
    ) {
      teletextGraphicsSelection.value = mosaicRect(
        teletextGraphicsStart,
        point,
      );
      teletextGraphicsWorkingBuffer = null;
      teletextGraphicsStart = null;
      renderTeletextPage();
      event.preventDefault();
      return;
    }
    if (
      point &&
      teletextGraphicsStart &&
      (teletextGraphicsTool.value === "line" ||
        teletextGraphicsTool.value === "rectangle")
    ) {
      applyTeletextGraphicsTool(teletextGraphicsStart, point);
    }
    teletextGraphicsStart = null;
    commitTeletextGraphicsStroke();
    event.preventDefault();
    return;
  }
  if (event.pointerType === "touch" && teletextPointerStart) {
    const dx = event.clientX - teletextPointerStart.x;
    const dy = event.clientY - teletextPointerStart.y;
    teletextPointerStart = null;
    if (Math.max(Math.abs(dx), Math.abs(dy)) >= 24) {
      const swipe = actionFromSwipe(dx, dy);
      if (swipe) dispatchTeletextAction(swipe);
      return;
    }
  }
  const point = teletextLatticePoint(event);
  if (!point) return;
  const source =
    event.pointerType === "touch"
      ? "touch"
      : event.pointerType === "pen"
        ? "pen"
        : "pointer";
  const focused = hitTestGridRegions(
    teletextRegions,
    point,
    source === "touch" ? 1 : 0,
  );
  if (focused) teletextFocusedRegionId.value = focused.id;
  const action = actionFromPoint(teletextRegions, point.x, point.y, source);
  if (action) {
    event.preventDefault();
    dispatchTeletextAction(action);
  }
}

/** Step the current page's subpage (clamped), for multi-screen docs. */
function teletextStepSubpage(delta: number): void {
  const lib = currentTeletextLibrary(teletextPage.value);
  if (!lib) return;
  const docIdx = teletextPage.value - lib.page - DOC_PAGE_OFFSET;
  if (docIdx < 0 || docIdx >= lib.docs.length) return;
  const total = currentDocScreens(lib.docs[docIdx]).length;
  if (total <= 1) return;
  teletextReader.value = stepTeletextSubpage(
    teletextReader.value,
    delta,
    total,
  );
  teletextTick = 0;
  renderTeletextPage();
}

function onSharedKeydown(event: KeyboardEvent) {
  if (activeTab.value === "teletext") {
    handleTeletextKeydown(event);
  } else if (activeTab.value === "terminal") {
    onTerminalKeydown(event);
  } else if (activeTab.value === "layer" && (event.metaKey || event.ctrlKey) && event.key.toLowerCase() === "z") {
    event.preventDefault();
    if (event.shiftKey) redoComposedLayerEdit();
    else undoComposedLayerEdit();
  }
}

/** Keep keyboard focus on the grid viewport when the user clicks the canvas
 *  (the canvas lives inside a shadow root, so a plain click does not focus
 *  the focusable viewport host — this made Terminal input appear dead). */
function focusGridContainer() {
  if (activeTab.value === "terminal") terminalInputCapture.value?.focus();
  else gridContainer.value?.focus();
}

/* ─── Terminal Tab ────────────────────────────────────────────────── */
const TERMINAL_SESSION_STORAGE_KEY = "ucode.terminal.session";
const TERMINAL_SESSION_PATTERN = /^[A-Za-z0-9][A-Za-z0-9._-]{7,63}$/;
const terminalSessionId = ref<string>("");
const terminalCommandsResumed = ref(false);
const terminalPromptState = ref<"idle" | "busy">("busy");
const terminalPromptGeneration = ref(0);
const depotState = ref<"checking" | "healthy" | "degraded" | "unavailable">("checking");
const depotArtifacts = ref(0);
const depotMissing = ref<string[]>([]);
const depotRetainedBytes = ref(0);

/** The interpreter session id survives a refresh so the console keeps the
 *  user's numbered program; a new tab gets its own interpreter. */
function resolveTerminalSessionId(): string {
  if (terminalSessionId.value) return terminalSessionId.value;
  try {
    const stored = sessionStorage.getItem(TERMINAL_SESSION_STORAGE_KEY) || "";
    if (TERMINAL_SESSION_PATTERN.test(stored)) {
      terminalSessionId.value = stored;
      return stored;
    }
    const created = (globalThis.crypto?.randomUUID?.() ?? `${Date.now()}-${Math.random()}`)
      .replace(/[^A-Za-z0-9]/g, "")
      .slice(0, 32)
      .padEnd(8, "0");
    sessionStorage.setItem(TERMINAL_SESSION_STORAGE_KEY, created);
    terminalSessionId.value = created;
    return created;
  } catch {
    const fallback = `terminal-${Date.now().toString(36)}`;
    terminalSessionId.value = fallback;
    return fallback;
  }
}

const terminalCommandsMeta = computed(() => {
  const runtime = terminalMode.value === "capsule" ? "Library title" : "BBC BASIC";
  if (terminalRuntimeState.value !== "connected") return `${runtime} · ${terminalRuntimeState.value}`;
  if (terminalPromptState.value === "busy") return `${runtime} · program running`;
  return terminalCommandsResumed.value
    ? `${runtime} · session resumed`
    : `${runtime} · at prompt`;
});

const depotStatusLabel = computed(() => {
  if (depotState.value === "checking") return "Depot …";
  if (depotState.value === "unavailable") return "Depot unavailable";
  const size = depotRetainedBytes.value >= 1024 * 1024
    ? `${(depotRetainedBytes.value / (1024 * 1024)).toFixed(1)} MB`
    : `${Math.round(depotRetainedBytes.value / 1024)} KB`;
  if (depotState.value === "degraded") return `Depot degraded · ${depotMissing.value.length} missing`;
  return `Depot ${depotArtifacts.value} · ${size}`;
});

const depotStatusDetail = computed(() => depotMissing.value.length
  ? `Missing Depot artifacts: ${depotMissing.value.join(", ")}`
  : undefined);

/** Read-only Depot health for the prompt. Never downloads or installs. */
async function loadDepotStatus(): Promise<void> {
  if (depotState.value !== "checking" && depotState.value !== "unavailable") return;
  try {
    const response = await fetch(`${UCORE_API}/api/ucode/depot`);
    if (!response.ok) throw new Error(`Depot API returned ${response.status}`);
    const payload = await response.json() as {
      state?: string;
      artifacts?: number;
      retainedBytes?: number;
      missing?: string[];
    };
    depotMissing.value = Array.isArray(payload.missing) ? payload.missing : [];
    depotArtifacts.value = Number(payload.artifacts) || 0;
    depotRetainedBytes.value = Number(payload.retainedBytes) || 0;
    const state = String(payload.state || "unavailable");
    depotState.value = state === "healthy" || state === "degraded" ? state : "unavailable";
  } catch {
    depotState.value = "unavailable";
  }
}

function terminalWebSocketUrl() {
  const url = new URL("/api/terminal/runtime/ws", UCORE_API);
  url.searchParams.set("session", resolveTerminalSessionId());
  url.searchParams.set("cols", String(TERMINAL_COLS));
  url.searchParams.set("rows", String(TERMINAL_ROWS));
  url.protocol = url.protocol === "https:" ? "wss:" : "ws:";
  return url.toString();
}

function sessionWebSocketUrl() {
  const url = new URL("/api/ucode/runtime/ws", UCORE_API);
  url.protocol = url.protocol === "https:" ? "wss:" : "ws:";
  return url.toString();
}

/** Block cursor visibility + the initial blink-then-solid behaviour. */
let terminalCursorVisible = true;
let terminalCursorBlinkTimer: number | null = null;

function ensureTerminalBuffer(): GridBuffer {
  if (
    !terminalBuffer ||
    terminalBuffer.length !== TERMINAL_ROWS ||
    terminalBuffer[0]?.length !== TERMINAL_COLS
  ) {
    terminalBuffer = createBuffer(TERMINAL_COLS, TERMINAL_ROWS);
  }
  return terminalBuffer;
}

/** Render the 40×25 content inside a 42×27 grid with a 1-cell black margin,
 *  plus the inverted block cursor. */
function terminalRender() {
  if (!activeCanvas) return;
  const cfg = tabConfigs.terminal; // 42×27
  const liveContent = ensureTerminalBuffer(); // 40×25
  const timeline = [...terminalScrollback, ...liveContent];
  const maxOffset = Math.max(0, timeline.length - TERMINAL_ROWS);
  terminalScrollOffset = Math.min(terminalScrollOffset, maxOffset);
  const start = Math.max(
    0,
    timeline.length - TERMINAL_ROWS - terminalScrollOffset,
  );
  const content = timeline.slice(start, start + TERMINAL_ROWS);

  const grid = createBuffer(cfg.cols, cfg.rows); // black margin ring
  for (let r = 0; r < TERMINAL_ROWS; r++) {
    for (let c = 0; c < TERMINAL_COLS; c++) {
      grid[r + TERMINAL_MARGIN][c + TERMINAL_MARGIN] = content[r][c];
    }
  }

  const cy =
    Math.max(0, Math.min(TERMINAL_ROWS - 1, terminalCursorY)) + TERMINAL_MARGIN;
  const cx =
    Math.max(0, Math.min(TERMINAL_COLS - 1, terminalCursorX)) + TERMINAL_MARGIN;
  if (terminalCursorVisible && terminalScrollOffset === 0) {
    const cell = grid[cy][cx];
    // Inverted-video block cursor.
    grid[cy][cx] = { char: cell.char, fg: cell.bg, bg: cell.fg };
  }
  activeCanvas.setBuffer(grid);
}

function terminalScrollLiveBuffer(buffer: GridBuffer): GridBuffer {
  const firstRow = buffer[0]?.map((cell) => ({ ...cell }));
  if (firstRow) {
    terminalScrollback.push(firstRow);
    if (terminalScrollback.length > TERMINAL_SCROLLBACK_LIMIT) {
      terminalScrollback.splice(
        0,
        terminalScrollback.length - TERMINAL_SCROLLBACK_LIMIT,
      );
    }
  }
  terminalScrollOffset = 0;
  return scrollBuffer(buffer, 1);
}

function stepTerminalScrollback(delta: number) {
  const maximum = terminalScrollback.length;
  terminalScrollOffset = Math.max(
    0,
    Math.min(maximum, terminalScrollOffset + delta),
  );
  terminalRender();
}

/** Blink the block cursor continuously while the terminal is active. */
function startTerminalCursorBlink() {
  terminalCursorVisible = true;
  terminalRender();
  if (terminalCursorBlinkTimer) clearInterval(terminalCursorBlinkTimer);
  terminalCursorBlinkTimer = window.setInterval(() => {
    terminalCursorVisible = !terminalCursorVisible;
    terminalRender();
  }, 500);
}

function stopTerminalCursorBlink() {
  if (terminalCursorBlinkTimer) clearInterval(terminalCursorBlinkTimer);
  terminalCursorBlinkTimer = null;
  terminalCursorVisible = true;
}

function terminalDisplayText(text: string): string {
  return terminalMode.value === "basic" ? text.replace(/[a-z]/g, char => char.toUpperCase()) : text;
}

function terminalPrintLine(text: string, fg = 7, bg = 0) {
  if (!activeCanvas) return;
  let buf = ensureTerminalBuffer();
  if (terminalCursorY >= TERMINAL_ROWS) {
    buf = terminalScrollLiveBuffer(buf);
    terminalCursorY = TERMINAL_ROWS - 1;
  }
  buf = writeString(buf, 0, terminalCursorY, terminalDisplayText(text), fg, bg);
  terminalBuffer = buf;
  terminalCursorX = 0;
  terminalCursorY++;
  terminalRender();
}

function terminalPutChar(char: string, fg = 7, bg = 0) {
  if (!activeCanvas) return;
  let buf = ensureTerminalBuffer();
  if (terminalCursorY >= TERMINAL_ROWS) {
    buf = terminalScrollLiveBuffer(buf);
    terminalCursorY = TERMINAL_ROWS - 1;
  }
  if (terminalCursorX >= TERMINAL_COLS) terminalNewLine();
  buf = terminalBuffer || buf;
  buf[terminalCursorY][terminalCursorX] = { char, fg, bg };
  terminalBuffer = buf;
  terminalCursorX++;
  terminalRender();
}

function terminalNewLine() {
  if (!activeCanvas) return;
  let buf = ensureTerminalBuffer();
  terminalCursorX = 0;
  terminalCursorY++;
  if (terminalCursorY >= TERMINAL_ROWS) {
    buf = terminalScrollLiveBuffer(buf);
    terminalCursorY = TERMINAL_ROWS - 1;
  }
  terminalBuffer = buf;
  terminalRender();
}

function terminalBackspace() {
  if (!activeCanvas || terminalCursorX <= 0) return;
  terminalCursorX--;
  const buf = ensureTerminalBuffer();
  buf[terminalCursorY][terminalCursorX] = { char: " ", fg: 7, bg: 0 };
  terminalBuffer = buf;
  terminalRender();
}

function terminalClearScreen(clearHistory = false) {
  if (!activeCanvas) return;
  terminalCursorX = 0;
  terminalCursorY = 0;
  terminalBuffer = createBuffer(TERMINAL_COLS, TERMINAL_ROWS);
  if (clearHistory) terminalScrollback = [];
  terminalScrollOffset = 0;
  terminalRender();
}

function terminalClearLineFromCursor() {
  if (!activeCanvas) return;
  const buf = ensureTerminalBuffer();
  for (let col = terminalCursorX; col < TERMINAL_COLS; col++) {
    buf[terminalCursorY][col] = { char: " ", fg: 7, bg: 0 };
  }
  terminalBuffer = buf;
  terminalRender();
}

function terminalClearDisplayFromCursor() {
  if (!activeCanvas) return;
  const buf = ensureTerminalBuffer();
  for (let row = terminalCursorY; row < TERMINAL_ROWS; row++) {
    const start = row === terminalCursorY ? terminalCursorX : 0;
    for (let col = start; col < TERMINAL_COLS; col++) {
      buf[row][col] = { char: " ", fg: 7, bg: 0 };
    }
  }
  terminalBuffer = buf;
  terminalRender();
}

function handleTerminalControlSequence(params: string, command: string) {
  if (command === "H" || command === "f") {
    const [row = "1", col = "1"] = params.split(";");
    terminalCursorY = Math.min(TERMINAL_ROWS - 1, Math.max(0, Number(row) - 1));
    terminalCursorX = Math.min(TERMINAL_COLS - 1, Math.max(0, Number(col) - 1));
  } else if (command === "J" && (params === "2" || params === "3")) {
    terminalClearScreen(params === "3");
  } else if (command === "J" && (params === "" || params === "0")) {
    terminalClearDisplayFromCursor();
  } else if (command === "K") {
    terminalClearLineFromCursor();
  } else if (command === "n" && params === "6") {
    // VT100 Device Status Report. BBC BASIC Console uses this to discover
    // the cursor location before presenting its immediate-mode prompt.
    sendTerminalInput(`\x1B[${terminalCursorY + 1};${terminalCursorX + 1}R`);
  }
}

function terminalWriteOutput(text: string) {
  let index = 0;
  while (index < text.length) {
    if (text[index] === "\x1B" && text[index + 1] === "]") {
      const bellEnd = text.indexOf("\x07", index + 2);
      const stEnd = text.indexOf("\x1B\\", index + 2);
      const end =
        bellEnd >= 0 ? bellEnd + 1 : stEnd >= 0 ? stEnd + 2 : text.length;
      index = end;
      continue;
    }
    if (text[index] === "\x1B" && text[index + 1] === "[") {
      const match = text.slice(index).match(/^\x1B\[([0-?]*)([ -/]*)([@-~])/);
      if (match) {
        handleTerminalControlSequence(match[1], match[3]);
        index += match[0].length;
        continue;
      }
    }
    const char = text[index];
    if (char === "\r") {
      terminalCursorX = 0;
      terminalAtLineStart = true;
    } else if (char === "\n") {
      terminalNewLine();
      terminalAtLineStart = true;
    } else if (char === "\b" || char === "\x7F") {
      terminalBackspace();
      terminalAtLineStart = false;
    } else if (char >= " ") {
      terminalAtLineStart = false;
      terminalPutChar(terminalDisplayText(char));
    }
    index++;
  }
}

/** Host-side authority for the prompt: the same handlers the tabs use. */
const sonicBridge: SonicBridge = {
  depotStatus: async () => {
    const response = await fetch(`${UCORE_API}/api/ucode/depot`);
    if (!response.ok) throw new Error(`Depot API returned ${response.status}`);
    const payload = await response.json() as {
      root?: string;
      artifacts?: number;
      retainedBytes?: number;
      reclaimableBytes?: number;
    };
    return {
      root: String(payload.root ?? ""),
      artifacts: Number(payload.artifacts ?? 0),
      retainedBytes: Number(payload.retainedBytes ?? 0),
      reclaimableBytes: Number(payload.reclaimableBytes ?? 0),
    };
  },
  listCapsules: async () => {
    const response = await fetch(`${UCORE_API}/api/ucode/library`);
    if (!response.ok) throw new Error(`Library API returned ${response.status}`);
    const payload = await response.json() as {
      titles?: Array<{ id: string; status: string; available?: boolean; launchable?: boolean }>;
    };
    return (payload.titles ?? []).map((title) => ({
      id: title.id,
      version: title.status,
      status: title.status,
      bytes: 0,
      verified: Boolean(title.launchable),
    }));
  },
  verifyCapsule: async (id: string) => {
    const response = await fetch(`${UCORE_API}/api/ucode/library/${encodeURIComponent(id)}/verify`, {
      method: "POST",
    });
    const payload = await response.json() as {
      verified?: boolean;
      entrySha256?: string | null;
      reason?: string | null;
    };
    return {
      id,
      healthy: Boolean(payload.verified),
      sha256: payload.entrySha256 ?? undefined,
      message: payload.reason ?? undefined,
    };
  },
};

const runSonicLine = createSonicCommandHandler(sonicBridge);

/** Run one host command and return the lines to print at the prompt. */
async function runHostCommand(command: HostCommand): Promise<string[]> {
  if (command.kind === "sonic") {
    try {
      const lines = await runSonicLine(command.line);
      return lines.map((line) => line.text);
    } catch (error) {
      return [`Sonic command failed: ${String(error)}`];
    }
  }

  if (command.kind === "library.list") {
    try {
      const response = await fetch(`${UCORE_API}/api/ucode/library`);
      if (!response.ok) throw new Error(`Library API returned ${response.status}`);
      const payload = await response.json() as {
        titles?: Array<{ id: string; title: string; status: string; launchable?: boolean }>;
      };
      const titles = payload.titles ?? [];
      return [
        `Library (${titles.length} titles)`,
        ...titles.map((title) => {
          const mark = title.launchable ? "*" : "!";
          return `  ${mark} ${title.id} ${title.status}`;
        }),
        "LIBRARY.RUN <id> launches a verified edition",
      ];
    } catch (error) {
      return [`Library unavailable: ${String(error)}`];
    }
  }

  if (command.kind === "library.run") {
    try {
      const response = await fetch(
        `${UCORE_API}/api/ucode/library/${encodeURIComponent(command.titleId)}/launch`,
        { method: "POST" },
      );
      const payload = await response.json() as {
        launchable?: boolean;
        reason?: string;
        titleId?: string;
      };
      if (!response.ok || !payload.launchable || !payload.titleId) {
        return [`Launch refused: ${payload.reason || `API returned ${response.status}`}`];
      }
      // Reuse the Library's verified-edition launch contract.
      terminalMode.value = "capsule";
      terminalActiveCapsuleId = payload.titleId;
      await nextTick();
      connectTerminalRuntime(payload.titleId);
      return [`Opening ${payload.titleId}…`, "Return to uCode Commands restores this session."];
    } catch (error) {
      return [`Launch failed: ${String(error)}`];
    }
  }

  if (command.kind === "teletext.open") {
    // Prepare the page now; switch tabs only after the console is clean, so no
    // pending line is left behind for the resumed session.
    await teletextNavigate(command.page);
    return [`Teletext ${command.page} opened; the interpreter session stays live.`];
  }

  return HOST_COMMAND_HELP;
}

/** Dispatch a submitted line. Ownership is decided once, here. */
async function dispatchSubmittedLine(line: string): Promise<void> {
  // The runtime already cancelled the echoed line, so routing is frozen only
  // until this decision lands.
  terminalSocket?.send(JSON.stringify({ type: "mode", atPrompt: false }));
  const help = /^help$/i.test(line.trim());
  const command = parseHostCommand(line);
  if (!command && !help) {
    terminalPromptState.value = "busy";
    terminalSocket?.send(JSON.stringify({ type: "dispatch", target: "interpreter", line }));
    return;
  }
  let lines: string[];
  try {
    lines = command ? await runHostCommand(command) : HOST_COMMAND_HELP;
  } catch (error) {
    // A host failure must still hand the prompt back, never wedge it.
    lines = [`${command?.kind ?? "Help"} failed: ${String(error)}`];
  }
  terminalPrintLine("", 7, 0);
  for (const text of lines) terminalPrintLine(text, 7, 0);
  terminalSocket?.send(JSON.stringify({ type: "dispatch", target: "host" }));
  if (command?.kind === "teletext.open") activeTab.value = "teletext";
  else terminalSocket?.send(JSON.stringify({ type: "redraw" }));
}

/** Return from a launched title to the same interpreter session. */
function returnToInterpreter(): void {
  if (terminalMode.value !== "capsule") return;
  terminalMode.value = "basic";
  terminalActiveCapsuleId = null;
  terminalSnapshot = null;
  connectTerminalRuntime();
}

function loadTerminalWelcome() {
  if (!activeCanvas) return;
  terminalScrollback = [];
  terminalScrollOffset = 0;
  terminalCursorX = 0;
  terminalCursorY = 0;
  terminalBuffer = createBuffer(TERMINAL_COLS, TERMINAL_ROWS);
  terminalRender();
  terminalAtLineStart = true;
  startTerminalCursorBlink();
}

function loadTerminalRuntime() {
  if (terminalActiveCapsuleId) {
    terminalSnapshot = null;
    terminalClearScreen(true);
    startTerminalCursorBlink();
    connectTerminalRuntime(terminalActiveCapsuleId);
    return;
  }
  const snapshot = terminalSnapshot;
  if (snapshot) {
    terminalBuffer = cloneBuffer(snapshot.buffer);
    terminalScrollback = cloneBuffer(snapshot.scrollback);
    terminalScrollOffset = snapshot.scrollOffset;
    terminalCursorX = snapshot.cursorX;
    terminalCursorY = snapshot.cursorY;
    terminalAtLineStart = snapshot.atLineStart;
    terminalRender();
    startTerminalCursorBlink();
  } else {
    loadTerminalWelcome();
  }
  connectTerminalRuntime(terminalActiveCapsuleId ?? undefined);
}

function saveTerminalView() {
  terminalSnapshot = {
    buffer: cloneBuffer(ensureTerminalBuffer()),
    scrollback: cloneBuffer(terminalScrollback),
    scrollOffset: terminalScrollOffset,
    cursorX: terminalCursorX,
    cursorY: terminalCursorY,
    atLineStart: terminalAtLineStart,
  };
}

/** A resumed session replays its whole backlog, so the viewport is rebuilt from
 *  that single authoritative stream instead of stacking on a stale snapshot. */
function resetTerminalViewportForReplay(): void {
  terminalScrollback = [];
  terminalScrollOffset = 0;
  terminalBuffer = createBuffer(TERMINAL_COLS, TERMINAL_ROWS);
  terminalCursorX = 0;
  terminalCursorY = 0;
  terminalAtLineStart = true;
  terminalSnapshot = null;
  terminalRender();
}

function connectTerminalRuntime(capsuleId?: string) {
  if (terminalReconnectTimer !== null) {
    window.clearTimeout(terminalReconnectTimer);
    terminalReconnectTimer = null;
  }
  const requestedKind = capsuleId ? "capsule" : terminalMode.value;
  if (
    terminalSocket &&
    terminalSocket.readyState <= WebSocket.OPEN &&
    terminalSessionKind === requestedKind &&
    (!capsuleId || terminalActiveCapsuleId === capsuleId)
  ) return;
  if (terminalSocket) terminalSocket.close(1000, "Changing Terminal session");
  terminalSessionKind = requestedKind;
  terminalActiveCapsuleId = capsuleId ?? null;
  terminalRuntimeState.value = "connecting";
  terminalPromptState.value = "busy";
  try {
    terminalSocket = new WebSocket(capsuleId ? sessionWebSocketUrl() : terminalWebSocketUrl());
  } catch (err) {
    terminalRuntimeState.value = "unavailable";
    terminalPrintLine(`Runtime socket unavailable: ${String(err)}`, 1, 0);
    return;
  }
  const socket = terminalSocket;
  socket.addEventListener("open", () => {
    if (terminalSocket !== socket) return;
    terminalReconnectAttempt = 0;
    terminalRuntimeState.value = "connected";
    if (terminalSessionKind === "capsule" && terminalActiveCapsuleId) {
      socket.send(JSON.stringify({
        protocol: "ucode-session/1",
        type: "start",
        session: "capsule",
        titleId: terminalActiveCapsuleId,
        cols: TERMINAL_COLS,
        rows: TERMINAL_ROWS,
      }));
    }
    if (terminalPendingInput) {
      socket.send(JSON.stringify(
        terminalSessionKind === "capsule"
          ? { protocol: "ucode-session/1", type: "input", channel: "keyboard", data: terminalPendingInput }
          : { type: "input", data: terminalPendingInput },
      ));
      terminalPendingInput = "";
    }
    terminalInputCapture.value?.focus();
  });
  socket.addEventListener("message", (event) => {
    if (terminalSocket !== socket) return;
    try {
      const payload = JSON.parse(String(event.data));
      if (payload.type === "ready") {
        terminalRuntimeState.value = "connected";
        terminalCommandsResumed.value = Boolean(payload.resumed);
        if (payload.resumed && payload.replayed) {
          // Clear before the replayed backlog streams in (ready arrives first).
          resetTerminalViewportForReplay();
        }
        if (typeof payload.sessionId === "string" && TERMINAL_SESSION_PATTERN.test(payload.sessionId)) {
          terminalSessionId.value = payload.sessionId;
          try {
            sessionStorage.setItem(TERMINAL_SESSION_STORAGE_KEY, payload.sessionId);
          } catch {
            /* storage unavailable: the session still lives for this page */
          }
        }
        // Resumed sessions replay their backlog into the viewport; the status
        // chip reports the resume so the replay is never written over.
      } else if (payload.type === "submit" && typeof payload.line === "string") {
        if (terminalSessionKind === "basic") void dispatchSubmittedLine(payload.line);
      } else if (payload.type === "prompt") {
        terminalPromptState.value = "idle";
        terminalPromptGeneration.value += 1;
      } else if (payload.type === "output") {
        const data = String(payload.data || "");
        terminalWriteOutput(data);
        // Only a newly written prompt can return ownership. Erasing the echoed
        // input also exposes the old prompt in the buffer while BASIC is busy.
        if (terminalSessionKind !== "basic") return;
        if (data.endsWith(">") && terminalCursorX === 1) {
          if (terminalPromptState.value !== "idle") {
            terminalPromptState.value = "idle";
            socket.send(JSON.stringify({ type: "mode", atPrompt: true }));
          }
        } else if (data.endsWith("?") && terminalPromptState.value !== "busy") {
          terminalPromptState.value = "busy";
          socket.send(JSON.stringify({ type: "mode", atPrompt: false }));
        }
      } else if (payload.type === "state" && payload.session === "capsule" && payload.state === "running")
        terminalRuntimeState.value = "connected";
      else if (payload.type === "error")
        terminalPrintLine(String(payload.message || "Runtime error"), 1, 0);
    } catch (err) {
      terminalPrintLine(`Runtime message error: ${String(err)}`, 1, 0);
    }
  });
  socket.addEventListener("close", (event) => {
    if (terminalSocket !== socket) return;
    terminalRuntimeState.value = "disconnected";
    terminalSocket = null;
    if (event.code === 1008) { terminalRuntimeState.value = "unavailable"; terminalPendingInput = ""; return; }
    if (activeTab.value === "terminal") {
      terminalPrintLine("[runtime disconnected; reconnecting…]", 3, 0);
      scheduleTerminalReconnect();
    }
  });
  socket.addEventListener("error", () => {
    if (terminalSocket !== socket) return;
    terminalRuntimeState.value = "error";
  });
}

function scheduleTerminalReconnect(): void {
  if (activeTab.value !== "terminal" || terminalReconnectTimer !== null) return;
  const delay = Math.min(500 * 2 ** terminalReconnectAttempt, 8_000);
  terminalReconnectAttempt += 1;
  terminalReconnectTimer = window.setTimeout(() => {
    terminalReconnectTimer = null;
    if (activeTab.value === "terminal" && !terminalSocket) {
      connectTerminalRuntime(terminalActiveCapsuleId ?? undefined);
    }
  }, delay);
}

function disconnectTerminalRuntime(reason = "Terminal tab inactive") {
  if (terminalReconnectTimer !== null) {
    window.clearTimeout(terminalReconnectTimer);
    terminalReconnectTimer = null;
  }
  terminalReconnectAttempt = 0;
  stopTerminalCursorBlink();
  terminalRuntimeState.value = "disconnected";
  terminalSocket?.close(1000, reason);
  terminalSocket = null;
  terminalPendingInput = "";
  if (terminalMode.value === "capsule") terminalMode.value = "basic";
  terminalSessionKind = terminalMode.value;
  terminalActiveCapsuleId = null;
  terminalCommandsResumed.value = false;
}

function sendTerminalInput(data: string) {
  if (!terminalSocket || terminalSocket.readyState !== WebSocket.OPEN) {
    terminalPendingInput = (terminalPendingInput + data).slice(-8192);
    connectTerminalRuntime(terminalActiveCapsuleId ?? undefined);
    return;
  }
  terminalSocket.send(JSON.stringify(
    terminalSessionKind === "capsule"
      ? { protocol: "ucode-session/1", type: "input", channel: "keyboard", data }
      : { type: "input", data },
  ));
}

const TERMINAL_KEY_SEQUENCES: Record<string, string> = {
  ArrowUp: "\x1B[A",
  ArrowDown: "\x1B[B",
  ArrowRight: "\x1B[C",
  ArrowLeft: "\x1B[D",
  Home: "\x1B[H",
  End: "\x1B[F",
  Insert: "\x1B[2~",
  Delete: "\x1B[3~",
};

function onTerminalTextInput(event: Event) {
  const input = event.target as HTMLTextAreaElement;
  if (terminalComposing) return;
  if (input.value) sendTerminalInput(input.value);
  input.value = "";
}

function onTerminalCompositionEnd(event: CompositionEvent) {
  terminalComposing = false;
  const input = event.target as HTMLTextAreaElement;
  const data = input.value || event.data;
  if (data) sendTerminalInput(data);
  input.value = "";
}

function onTerminalKeydown(event: KeyboardEvent) {
  if (activeTab.value !== "terminal") return;
  if (event.metaKey || event.altKey || event.isComposing) return;
  if (event.ctrlKey && event.key.length === 1) {
    const code = event.key.toUpperCase().charCodeAt(0);
    if (code >= 64 && code <= 95) {
      event.preventDefault();
      sendTerminalInput(String.fromCharCode(code - 64));
    }
    return;
  }
  if (event.key === "PageUp") {
    event.preventDefault();
    stepTerminalScrollback(TERMINAL_ROWS - 2);
  } else if (event.key === "PageDown") {
    event.preventDefault();
    stepTerminalScrollback(-(TERMINAL_ROWS - 2));
  } else if (event.key === "End" && terminalScrollOffset > 0) {
    event.preventDefault();
    terminalScrollOffset = 0;
    terminalRender();
  } else if (event.key in TERMINAL_KEY_SEQUENCES) {
    event.preventDefault();
    sendTerminalInput(TERMINAL_KEY_SEQUENCES[event.key]);
  } else if (event.key === "Enter") {
    event.preventDefault();
    sendTerminalInput("\r");
  } else if (event.key === "Backspace") {
    event.preventDefault();
    sendTerminalInput("\x7F");
  } else if (event.key === "Tab") {
    event.preventDefault();
    sendTerminalInput("\t");
  } else if (
    event.currentTarget !== terminalInputCapture.value &&
    event.key.length === 1
  ) {
    event.preventDefault();
    sendTerminalInput(event.key);
  }
}

/* ─── Layer Tab ───────────────────────────────────────────────────── */
const worldStack = ref<WorldStackDocument>(createWorldStack());
const worldGridlineSpacing = ref("8×8");
watch(worldGridlineSpacing, renderWorldGrid);
const worldStackReady = ref(false);
const editingWorldAddress = ref<string | null>(null);
const gridDotsW = squareDotsW;
const gridDotsH = squareDotsH;
const gridMeasurements = computed(() => [
  `${layerCols.value}×${layerRows.value} square cells`,
  `${gridDotsW}×${gridDotsH} dots per cell`,
  `${layerCols.value * gridDotsW}×${layerRows.value * gridDotsH} dots`,
]);
const activeWorldAddress = computed(() => worldStack.value.activeAddress);
const worldGrids = computed(() => worldStack.value.grids);
/** The grids the Links panel may join; it needs nothing but an address and a name. */
const worldLinkGrids = computed(() =>
  worldGrids.value.map(grid => ({ address: grid.address, name: grid.name }))
);

const WORLD_OVERVIEW_ADDRESS = "L200-5533";
const AUSTRALIA_OVERVIEW_ADDRESS = "L200-0A33";
const WORLD_DIRECTIONS = ["Northwest", "Northeast", "Southwest", "Southeast"];

const worldNavigation = computed(() => {
  const grids = worldGrids.value;
  const addresses = new Set(grids.map(grid => grid.address));
  const parentOf = (address: string) => {
    const parent = parentWorldAddress(address);
    return parent && addresses.has(parent) ? parent : null;
  };
  const rootOf = (address: string) => {
    for (let parent = parentOf(address); parent; parent = parentOf(address)) address = parent;
    return address;
  };
  const active = activeWorldAddress.value;
  const root = rootOf(active);
  const parent = parentOf(active);
  const ancestors = new Set<string>();
  for (let address = parent; address; address = parentOf(address)) ancestors.add(address);
  const rows = grids.filter(grid => rootOf(grid.address) === root)
    .map((grid, index) => ({ grid, number: String(index + 1).padStart(2, "0") }))
    .filter(({ grid }) => grid.address === active || ancestors.has(grid.address) ||
      parentOf(grid.address) === active || (parent !== null && parentOf(grid.address) === parent));
  return { root, parent, rows, roots: grids.filter(grid => !parentOf(grid.address)) };
});

const australiaLocatorHost = ref<HTMLElement>();
const australiaLocator = computed(() => {
  if (worldNavigation.value.root !== AUSTRALIA_OVERVIEW_ADDRESS ||
      activeWorldAddress.value === AUSTRALIA_OVERVIEW_ADDRESS) return null;
  const root = parseWorldAddress(AUSTRALIA_OVERVIEW_ADDRESS)!;
  const active = parseWorldAddress(activeWorldAddress.value);
  const overview = worldGrids.value.find(grid => grid.address === AUSTRALIA_OVERVIEW_ADDRESS);
  if (!active || !overview) return null;
  const scale = 2 ** ((active.level - root.level) / WORLD_LEVEL_STEP);
  const w = WORLD_GRID_COLS / scale;
  const h = WORLD_GRID_ROWS / scale;
  return {
    buffer: overview.buffer,
    outline: { x: (active.column - root.column * scale) * w, y: (active.row - root.row * scale) * h, w, h },
  };
});

watch([australiaLocatorHost, australiaLocator], ([host, locator]) => {
  if (!host || !locator) return;
  let canvas = host.querySelector<GridUICanvasElement>("gridui-canvas");
  if (!canvas) {
    canvas = createGridUICanvas({ cols: WORLD_GRID_COLS, rows: WORLD_GRID_ROWS, squareCells: true, font: "pressstart2p" });
    host.appendChild(canvas);
  }
  canvas.setBuffer(locator.buffer, gridGlyphPreviews(locator.buffer), locator.outline);
}, { flush: "post" });

/** Persist an authored seam set on the stack; the document is the only store. */
function applyWorldLinks(links: EdgeLink[]): void {
  worldStack.value = { ...worldStack.value, links };
}

function initializeWorldStack(): void {
  if (worldStackReady.value) return;
  const seeds = [
    { address: WORLD_OVERVIEW_ADDRESS, name: "World overview", source: worldMapSeed as LayerMap, depth: 2 },
    { address: "L200-0033", name: "Moon", source: moonMapSeed as LayerMap, depth: 1 },
    { address: AUSTRALIA_OVERVIEW_ADDRESS, name: "Australia", source: regionMapSeed as LayerMap, depth: 2 },
  ];
  const grids = seeds.flatMap(({ address, name, source, depth }) => {
    const queue = [{ address, name, source, depth }];
    const result: WorldGridDocument[] = [];
    for (let index = 0; index < queue.length; index++) {
      const entry = queue[index];
      const grid = createWorldGrid(entry.address, entry.name);
      grid.buffer = loadLayerMap(entry.source);
      result.push(grid);
      if (entry.depth === 0) continue;
      childWorldAddresses(entry.address).forEach((child, quadrant) => {
        const direction = WORLD_DIRECTIONS[quadrant];
        queue.push({
          address: child,
          name: index === 0 ? `${direction} region` : `${entry.name.replace(/ region$/, "")} · ${direction}`,
          source: worldQuadrant(entry.source, quadrant % 2 === 0 ? 0 : 1, quadrant < 2 ? 0 : 1),
          depth: entry.depth - 1,
        });
      });
    }
    return result;
  });
  worldStack.value = { ...createWorldStack(WORLD_OVERVIEW_ADDRESS), grids };
  worldStackReady.value = true;
}

function activeWorldGrid() {
  return worldStack.value.grids.find((grid) => grid.address === worldStack.value.activeAddress) ?? null;
}

const worldViewport = computed<WorldGridDocument[][]>(() => {
  const active = activeWorldGrid();
  if (!active) return [];
  const parent = parentWorldAddress(active.address);
  if (worldNavigation.value.root === AUSTRALIA_OVERVIEW_ADDRESS) return [[active]];
  const visible = new Map(worldGrids.value.filter(grid => grid.visible).map(grid => [grid.address, grid]));
  if (parent) {
    const siblings = childWorldAddresses(parent);
    const index = siblings.indexOf(active.address);
    const row = Math.floor(index / 2) * 2;
    const neighbor = visible.get(siblings[index ^ 1]);
    if (neighbor && index >= 0) {
      return [siblings.slice(row, row + 2).map(address => address === active.address ? active : neighbor)];
    }
  }
  return [[active]];
});

const worldOverviewTiles = computed(() => {
  const active = activeWorldGrid();
  if (active?.address !== WORLD_OVERVIEW_ADDRESS || worldViewport.value[0]?.length !== 1 ||
      !worldGrids.value.some(grid => grid.visible && parentWorldAddress(grid.address) === active.address)) return [];

  // Project the two longitude halves onto square-cell tiles without repeating labels.
  return [0, 1].map(side => active.buffer.map(row =>
    row.slice(side * WORLD_GRID_COLS / 2, (side + 1) * WORLD_GRID_COLS / 2)
      .flatMap((cell: GridStampCell) => {
        const left = cell.span ? { ...cell, span: { w: cell.span.w * 2, h: cell.span.h } } : cell;
        const right = cell.char === "█" && cell.mosaic && !cell.span
          ? cell
          : { char: " ", fg: cell.fg, bg: cell.bg };
        return [left, right];
      })));
});

const worldViewportMeasurement = computed(() => {
  const cols = (worldOverviewTiles.value.length || worldViewport.value[0]?.length || 0) * WORLD_GRID_COLS;
  const rows = worldViewport.value.length * WORLD_GRID_ROWS;
  return `${cols}×${rows} cells · ${cols * squareDotsW}×${rows * squareDotsH} dots`;
});

function renderWorldGrid(): void {
  if (!activeCanvas || !worldViewport.value.length) return;
  const tileRows = worldOverviewTiles.value.length
    ? [worldOverviewTiles.value]
    : worldViewport.value.map(row => row.map(grid => grid.buffer));
  const spacing = worldGridlineSpacing.value;
  const pitch = spacing === "off" ? singleCell : parseGridRatio(spacing);
  const buffer = tileRows.flatMap(tiles => {
    const rendered = tiles.map(tile => renderLayerMapResolution(tile, pitch));
    return Array.from({ length: WORLD_GRID_ROWS }, (_, index) => rendered.flatMap(tile => tile[index].map(cell => ({ ...cell }))));
  });
  activeCanvas.setAttribute("cols", String(buffer[0].length));
  activeCanvas.setAttribute("rows", String(buffer.length));
  activeCanvas.setAttribute("grid-step-x", String(pitch.w));
  activeCanvas.setAttribute("grid-step-y", String(pitch.h));
  activeCanvas.toggleAttribute("gridlines", spacing !== "off");
  activeCanvas.setAttribute("tile-columns", String(WORLD_GRID_COLS));
  const selectedTile = worldViewport.value[0].findIndex(grid => grid.address === activeWorldAddress.value);
  const outline = !worldOverviewTiles.value.length && tileRows[0].length > 1 && selectedTile >= 0
    ? { x: selectedTile * WORLD_GRID_COLS, y: 0, w: WORLD_GRID_COLS, h: WORLD_GRID_ROWS }
    : undefined;
  activeCanvas.setBuffer(buffer, gridGlyphPreviews(buffer), outline);
  gridContainer.value?.setAttribute("aria-label",
    `World map · ${worldViewportMeasurement.value} · ${worldViewport.value.flat().map(grid => grid.address).join(", ")}`);
}

function onWorldCellClick(event: CustomEvent<{ col: number; row: number }>): void {
  if (activeTab.value !== "layer") return;
  const { col, row } = event.detail;
  const isOverview = worldOverviewTiles.value.length > 0;
  const tile = worldViewport.value[Math.floor(row / WORLD_GRID_ROWS)]?.[isOverview ? 0 : Math.floor(col / WORLD_GRID_COLS)];
  if (!tile) return;
  if (tile.address !== activeWorldAddress.value) {
    selectWorldGrid(tile.address);
    return;
  }
  if (!worldGrids.value.some(grid => grid.visible && parentWorldAddress(grid.address) === tile.address)) return;
  const side = Number(isOverview ? col >= WORLD_GRID_COLS : col % WORLD_GRID_COLS >= WORLD_GRID_COLS / 2);
  const band = Number(row % WORLD_GRID_ROWS >= WORLD_GRID_ROWS / 2);
  const child = childWorldAddresses(tile.address)[band * 2 + side];
  if (worldGrids.value.some(grid => grid.visible && grid.address === child)) selectWorldGrid(child);
}

function selectWorldGrid(address: string): void {
  if (!worldGrids.value.some(grid => grid.address === address)) return;
  worldStack.value = { ...worldStack.value, activeAddress: address };
  renderWorldGrid();
}

function addWorldChild(): void {
  const parent = activeWorldGrid();
  if (!parent) return;
  const address = childWorldAddresses(parent.address).find(
    (candidate) => !worldStack.value.grids.some((grid) => grid.address === candidate),
  );
  if (!address) return;
  const child = createWorldGrid(address, `Grid ${address}`);
  worldStack.value = { ...worldStack.value, activeAddress: address, grids: [...worldStack.value.grids, child] };
  renderWorldGrid();
}

function deleteWorldGrid(): void {
  if (worldStack.value.grids.length <= 1) return;
  const grids = worldStack.value.grids.filter((grid) => grid.address !== worldStack.value.activeAddress);
  worldStack.value = { ...worldStack.value, grids, activeAddress: grids[0].address };
  renderWorldGrid();
}

function editWorldGrid(): void {
  const grid = activeWorldGrid();
  if (!grid) return;
  editingWorldAddress.value = grid.address;
  LAYER_COLS = WORLD_GRID_COLS;
  LAYER_ROWS = WORLD_GRID_ROWS;
  layerCols.value = WORLD_GRID_COLS;
  layerRows.value = WORLD_GRID_ROWS;
  resetGridDocument(grid.buffer, true);
  gridInitialized = true;
  activeTab.value = "grid";
}

/* ─── Layer Map Seeds ──────────────────────────────────────────────── */
const layerMapName = ref<"world" | "moon" | "region">("world");
let layerComposer = new LayerComposer();
let composedLayerInitialized = false;
let layerUndoStack: LayerProjectDocument[] = [];
let layerRedoStack: LayerProjectDocument[] = [];
const layerComposerTick = ref(0);
const selectedComposedLayerId = ref<string | null>(null);
const composedLayers = computed<ComposedLayer[]>(() => {
  void layerComposerTick.value;
  return layerComposer.list();
});
const selectedComposedLayer = computed(() => {
  void layerComposerTick.value;
  return selectedComposedLayerId.value
    ? layerComposer.getLayer(selectedComposedLayerId.value)
    : null;
});
const canMergeComposedLayer = computed(() => {
  const layers = composedLayers.value;
  const index = layers.findIndex(
    (layer) => layer.id === selectedComposedLayerId.value,
  );
  return index > 0;
});

const LAYER_MAPS: {
  id: "world" | "moon" | "region";
  label: string;
  seed: LayerMap;
}[] = [
  { id: "world", label: "World", seed: worldMapSeed as LayerMap },
  { id: "moon", label: "Moon", seed: moonMapSeed as LayerMap },
  { id: "region", label: "Region", seed: regionMapSeed as LayerMap },
];

function loadLayerMapByName(name: "world" | "moon" | "region") {
  layerMapName.value = name;
  if (!activeCanvas) return;
  const map = LAYER_MAPS.find((m) => m.id === name);
  if (!map) return;
  const r = map.seed.rows;
  const c = map.seed.cols;
  const buffers = loadLayerMapBuffers(map.seed);
  layerComposer = new LayerComposer();
  for (const [zIndex, id] of BASELINE_LAYER_NAMES.entries()) {
    const source = map.seed.layers.find((layer) => layer.id === id);
    let buffer = buffers.get(id) ?? createBuffer(c, r);
    if (id === "foreground") {
      buffer = writeString(buffer, 0, r - 1, `${map.seed.name} · ${c}×${r}`, 7, 1);
    }
    const layer = layerComposer.createLayer({
      name: source?.name ?? id[0].toUpperCase() + id.slice(1),
      zIndex,
      buffer,
      visible: source?.visible ?? id === "terrain",
      opacity: source?.opacity ?? 1,
      blendMode: source?.blendMode ?? "normal",
      locked: source?.locked ?? false,
    });
    if (id === "terrain") selectedComposedLayerId.value = layer.id;
  }
  layerComposerTick.value++;
  composedLayerInitialized = true;
  resetComposedLayerHistory();
  renderComposedLayers();
}

function resetComposedLayerHistory(): void {
  layerUndoStack = [];
  layerRedoStack = [];
}

function checkpointComposedLayers(): void {
  layerUndoStack.push(serializeLayerProject(layerComposer, selectedComposedLayerId.value));
  if (layerUndoStack.length > 100) layerUndoStack.shift();
  layerRedoStack = [];
}

function restoreComposedLayerDocument(document: LayerProjectDocument): void {
  const restored = deserializeLayerProject(document);
        layerComposer = restored.composer;
        composedLayerInitialized = true;
  selectedComposedLayerId.value = restored.selectedLayerId;
  renderComposedLayers();
}

function undoComposedLayerEdit(): void {
  const previous = layerUndoStack.pop();
  if (!previous) return;
  layerRedoStack.push(serializeLayerProject(layerComposer, selectedComposedLayerId.value));
  restoreComposedLayerDocument(previous);
}

function redoComposedLayerEdit(): void {
  const next = layerRedoStack.pop();
  if (!next) return;
  layerUndoStack.push(serializeLayerProject(layerComposer, selectedComposedLayerId.value));
  restoreComposedLayerDocument(next);
}

function layerCellPoint(event: PointerEvent): { col: number; row: number } | null {
  if (!activeCanvas) return null;
  const rect = activeCanvas.getBoundingClientRect();
  if (!rect.width || !rect.height) return null;
  const cfg = tabConfigs.layer;
  return {
    col: Math.max(0, Math.min(cfg.cols - 1, Math.floor(((event.clientX - rect.left) / rect.width) * cfg.cols))),
    row: Math.max(0, Math.min(cfg.rows - 1, Math.floor(((event.clientY - rect.top) / rect.height) * cfg.rows))),
  };
}

function paintSelectedLayer(event: PointerEvent): void {
  const layer = selectedComposedLayer.value;
  const point = layerCellPoint(event);
  if (!layer || !point || layer.locked || !layer.visible) return;
  checkpointComposedLayers();
  const buffer = cloneBuffer(layer.buffer);
  const erase = currentTool.value === "erase";
  buffer[point.row][point.col] = erase
    ? { char: " ", fg: 7, bg: 0 }
    : { char: selectedChar.value || " ", fg: selectedFg.value, bg: selectedBg.value };
  layerComposer.setLayerBuffer(layer.id, buffer);
  renderComposedLayers();
}

function renderComposedLayers(): void {
  if (!activeCanvas) return;
  activeCanvas.setBuffer(layerComposer.compose());
  layerComposerTick.value++;
}

function addComposedLayer(): void {
  checkpointComposedLayers();
  const cfg = tabConfigs.layer;
  const layer = layerComposer.createLayer({
    name: `Layer ${composedLayers.value.length + 1}`,
    cols: cfg.cols,
    rows: cfg.rows,
  });
  selectedComposedLayerId.value = layer.id;
  renderComposedLayers();
}

function duplicateComposedLayer(): void {
  if (!selectedComposedLayerId.value) return;
  checkpointComposedLayers();
  const layer = layerComposer.duplicateLayer(selectedComposedLayerId.value);
  if (layer) selectedComposedLayerId.value = layer.id;
  renderComposedLayers();
}

function deleteComposedLayer(): void {
  if (!selectedComposedLayerId.value || composedLayers.value.length <= 1) return;
  checkpointComposedLayers();
  const current = selectedComposedLayerId.value;
  layerComposer.deleteLayer(current);
  selectedComposedLayerId.value = layerComposer.list().at(-1)?.id ?? null;
  renderComposedLayers();
}

function moveComposedLayer(delta: number): void {
  if (!selectedComposedLayerId.value) return;
  const layers = layerComposer.list();
  const index = layers.findIndex((layer) => layer.id === selectedComposedLayerId.value);
  if (index < 0) return;
  checkpointComposedLayers();
  layerComposer.reorderLayer(selectedComposedLayerId.value, index + delta);
  renderComposedLayers();
}

function toggleComposedLayerVisibility(): void {
  const layer = selectedComposedLayer.value;
  if (!layer) return;
  checkpointComposedLayers();
  layerComposer.setLayerVisibility(layer.id, !layer.visible);
  renderComposedLayers();
}

function toggleComposedLayerLock(): void {
  const layer = selectedComposedLayer.value;
  if (!layer) return;
  checkpointComposedLayers();
  if (layer.locked) layerComposer.unlockLayer(layer.id);
  else layerComposer.lockLayer(layer.id);
  renderComposedLayers();
}

function setComposedLayerBlend(event: Event): void {
  const id = selectedComposedLayerId.value;
  if (!id) return;
  checkpointComposedLayers();
  const blendMode = (event.target as HTMLSelectElement).value as BlendMode;
  layerComposer.setLayerBlendMode(id, blendMode);
  renderComposedLayers();
}

function setComposedLayerOpacity(event: Event): void {
  const id = selectedComposedLayerId.value;
  if (!id) return;
  checkpointComposedLayers();
  const opacity = Number((event.target as HTMLInputElement).value);
  layerComposer.setLayerOpacity(id, opacity);
  renderComposedLayers();
}

function mergeComposedLayerDown(): void {
  const layers = layerComposer.list();
  const index = layers.findIndex(
    (layer) => layer.id === selectedComposedLayerId.value,
  );
  if (index <= 0) return;
  checkpointComposedLayers();
  const merged = layerComposer.mergeLayers(layers[index - 1].id, layers[index].id);
  if (merged) selectedComposedLayerId.value = merged.id;
  renderComposedLayers();
}

function loadLayerDemo() {
  loadLayerMapByName(layerMapName.value);
}

/* ─── Glyph Inspector ─────────────────────────────────────────────── */
const glyphCatalogue = ref<CharacterCatalogueEntry[]>([...CHARACTER_CATALOGUE]);
const gridAssetsById = computed(() => new Map(glyphCatalogue.value.map(item => [item.id, item])));
const glyphImportInput = ref<HTMLInputElement>();
const glyphSearch = ref("");
const glyphCategory = ref<CharacterCatalogueCategory>("glyph");
const selectedGlyphEntry = ref<CharacterCatalogueEntry | null>(null);
const glyphAllMatches = computed(() =>
  searchCharacterCatalogue(glyphCatalogue.value, {
    text: glyphSearch.value,
    category: glyphCategory.value,
  }),
);

const gridFamily = ref<GlyphFamily | "all">("all");
const gridGlyphMatches = computed(() =>
  glyphCollection(glyphCatalogue.value, {
    families: gridFamily.value === "all" ? undefined : [gridFamily.value],
    text: glyphSearch.value,
  }).map(item => {
      const code = symbolCodePoint(item.preview);
      const terminal = item.kind === "glyph" && item.family === "terminal";
      const bitmap = terminal && code !== null && terminalGlyphRenderer.hasGlyph(code)
        ? {
            width: terminalGlyphRenderer.glyphW,
            height: terminalGlyphRenderer.glyphH,
            pixels: terminalGlyphRenderer.getBitmap(code),
          }
        : item.bitmap;
      return { item, bitmap, square: usesSquareFootprint(item.preview, item), badge: collectionBadge(item) };
    }),
);

const GLYPH_SETS = [
  { id: "characters", label: "Characters", category: "glyph" },
  { id: "pressstart2p", label: "Press Start 2P", category: "glyph", font: "pressstart2p" },
  { id: "bedstead", label: "Bedstead", category: "glyph", font: "bedstead" },
  { id: "symbol", label: "Symbols", category: "symbol" },
  { id: "icon", label: "Icons", category: "icon" },
  { id: "emoji", label: "Emoji", category: "emoji" },
  { id: "teletext-mosaic", label: "Mosaics", category: "teletext-mosaic" },
  { id: "sprite", label: "Sprites", category: "sprite" },
  { id: "bob", label: "BOBs", category: "bob" },
  { id: "all", label: "All sets", category: "all" },
] as const satisfies readonly {
  id: string; label: string; category: CharacterCatalogueCategory; font?: string;
}[];
const glyphSet = ref<(typeof GLYPH_SETS)[number]["id"]>("characters");
const currentGlyphSet = computed(() => GLYPH_SETS.find(set => set.id === glyphSet.value) ?? GLYPH_SETS[0]);
const inspectorGlyphRenderer = computed(() =>
  glyphSet.value === "pressstart2p" ? terminalGlyphRenderer : glyphSet.value === "bedstead" ? bedsteadGlyphRenderer : undefined,
);
const inspectorGlyphMatches = computed(() => {
  const matches = searchCharacterCatalogue(glyphCatalogue.value, {
    text: glyphSearch.value,
    category: currentGlyphSet.value.category,
  });
  const renderer = inspectorGlyphRenderer.value;
  return renderer ? matches.filter(item => {
    const code = symbolCodePoint(item.preview);
    return code !== null && renderer.hasGlyph(code);
  }) : matches;
});

watch([glyphSearch, glyphSet], () => {
  selectedGlyphEntry.value = null;
  if (activeTab.value === "glyphs") {
    if (gridContainer.value) gridContainer.value.scrollTop = 0;
    loadGlyphInspector();
  }
});

const glyphInspectorColumns = ref(tabConfigs.glyphs.cols);
const glyphInspectorRows = computed(() => Math.max(1, Math.ceil(inspectorGlyphMatches.value.length / glyphInspectorColumns.value)));

watch([gridContainer, activeTab], ([viewport, tab], _, onCleanup) => {
  if (!viewport || tab !== "glyphs") return;
  const observer = new ResizeObserver(([entry]) => {
    const cols = Math.max(1, Math.floor(entry.contentRect.width / 36));
    if (cols === glyphInspectorColumns.value) return;
    glyphInspectorColumns.value = cols;
    loadGlyphInspector();
  });
  observer.observe(viewport);
  onCleanup(() => observer.disconnect());
}, { flush: "post" });

function mosaicAssetPattern(id: string) {
  const mosaic = /^teletext-mosaic:(contiguous|separated):(\d+)$/.exec(id);
  return mosaic ? { pattern: Number(mosaic[2]), separated: mosaic[1] === "separated" } : undefined;
}

function glyphPreview(item: CharacterCatalogueEntry): GlyphPreview | undefined {
  if (item.kind === "icon" || item.kind === "emoji") return item.kind;
  const mosaic = mosaicAssetPattern(item.id);
  if (!mosaic) return item.bitmap ?? item.frames?.[0];

  const { glyphW: width, glyphH: height } = SQUARE_CELL;
  const { pattern, separated } = mosaic;
  const pixels = Array.from(rasterizeMosaic(width, height, pattern, separated), Boolean);
  return { width, height, pixels };
}

function loadGlyphInspector() {
  if (!activeCanvas) return;
  const cols = glyphInspectorColumns.value;
  const matches = inspectorGlyphMatches.value;
  const set = currentGlyphSet.value;
  activeCanvas.setAttribute("font", "font" in set ? set.font : tabConfigs.glyphs.font);
  const rows = glyphInspectorRows.value;
  activeCanvas.setAttribute("cols", String(cols));
  activeCanvas.setAttribute("rows", String(rows));
  const buffer = createBuffer(cols, rows);
  const previews = new Map<number, GlyphPreview>();
  matches.forEach((item, index) => {
    const preview = glyphPreview(item);
    if (preview) previews.set(index, preview);
    buffer[Math.floor(index / cols)][index % cols] = {
      char: item.preview,
      fg: item.kind === "teletext-mosaic" ? 6 : 7,
      bg: 0,
    };
  });
  activeCanvas.setBuffer(buffer, previews);
  const canvas = activeCanvas;
  nextTick(() => canvas.refit());
}

function selectGlyphEntry(item: CharacterCatalogueEntry): void {
  selectedGlyphEntry.value = item;
  editSelectedGlyph();
}

function onGlyphCellClick(event: CustomEvent): void {
  if (activeTab.value !== "glyphs") return;
  const { col, row } = event.detail ?? {};
  if (typeof col !== "number" || typeof row !== "number" || row < 0) return;
  selectedGlyphEntry.value =
    inspectorGlyphMatches.value[row * glyphInspectorColumns.value + col] ?? null;
  if (selectedGlyphEntry.value) editSelectedGlyph();
}

function editSelectedGlyph(): void {
  const item = selectedGlyphEntry.value;
  if (!item?.preview) return;
  pixelSymbol.value = item.preview;
  activeTab.value = "pixel";
  const renderer = inspectorGlyphRenderer.value;
  nextTick(() => {
    if (item.bitmap) loadCatalogueBitmapInPixel(item);
    else if (renderer) loadGlyphFromFont(renderer);
    else selectPixelSymbol(item.preview);
  });
}

function catalogueBitmapBuffer(
  bitmap: NonNullable<CharacterCatalogueEntry["bitmap"]>,
): ReturnType<typeof createPixelBuffer> {
  const { w, h } = pixelCell.value;
  const buffer = createPixelBuffer(0, w, h);
  const scale = Math.max(1, Math.min(
    Math.floor((w - 2) / bitmap.width),
    Math.floor((h - 2) / bitmap.height),
  ));
  const drawWidth = bitmap.width * scale;
  const drawHeight = bitmap.height * scale;
  const originX = Math.floor((w - drawWidth) / 2);
  const originY = Math.floor((h - drawHeight) / 2);
  bitmap.pixels.forEach((enabled, index) => {
    if (!enabled) return;
    const sourceX = index % bitmap.width;
    const sourceY = Math.floor(index / bitmap.width);
    for (let dy = 0; dy < scale; dy++) for (let dx = 0; dx < scale; dx++) {
      buffer[(originY + sourceY * scale + dy) * w + originX + sourceX * scale + dx] = 7;
    }
  });
  return buffer;
}

const teletextHandoff = ref<TeletextHandoff | null>(null);
const teletextDraft = ref<HandoffDraft | null>(null);
const teletextHandoffNote = computed(() =>
  teletextHandoff.value ? `Editing ${describeHandoff(teletextHandoff.value)}` : "",
);

/**
 * Open one cell from the approvals matrix in the manual Pixel Editor, at the editor's own
 * resolution. The approved Reader edition is untouched — nothing here writes to
 * `uCode/library/teletext/after-hours`; only the editor buffer is filled.
 */
function openTeletextHandoff(handoff: TeletextHandoff): void {
  teletextHandoff.value = handoff;
  activeTab.value = "pixel";
  nextTick(() => {
    const { w, h } = pixelCell.value;
    const pixels = maskToPixels(handoff.cell.mask, handoff.cell.fg, w, h);
    pixelEditor = new PixelEditor(pixels, w, h);
    pixelAnimation = new PixelAnimation(pixels, w, h);
    pixelAnimation.select(0);
    pixelFrameTick.value++;
    renderPixelBuffer();
  });
}

/** Hand the edit back as a draft; the matrix marks that layer as needing review. */
function returnTeletextDraft(): void {
  const handoff = teletextHandoff.value;
  if (!handoff || !pixelEditor) return;
  const { w, h } = pixelCell.value;
  const pixels = pixelEditor.buffer;
  teletextDraft.value = draftFromEdit(
    handoff,
    maskFromPixels(pixels, w, h),
    dominantColour(pixels, handoff.cell.fg),
  );
  teletextHandoff.value = null;
  activeTab.value = "teletext";
}

function loadCatalogueBitmapInPixel(item: CharacterCatalogueEntry): void {
  if (!item.bitmap) return;
  const { w, h } = pixelCell.value;
  const first = catalogueBitmapBuffer(item.bitmap);
  pixelEditor = new PixelEditor(first, w, h);
  pixelAnimation = new PixelAnimation(first, w, h);
  for (const frame of item.frames?.slice(1) ?? []) {
    pixelAnimation.add(catalogueBitmapBuffer(frame));
  }
  pixelAnimation.select(0);
  pixelFrameTick.value++;
  renderPixelBuffer();
}

function sendSelectedGlyphToGrid(): void {
  const item = selectedGlyphEntry.value;
  if (!item) return;
  selectGridAsset(item);
  activeTab.value = "grid";
}

function addSelectedGlyphToLayer(): void {
  const item = selectedGlyphEntry.value;
  if (!item) return;
  activeTab.value = "layer";
  nextTick(() => nextTick(() => {
    const base = layerComposer.list()[0];
    const cols = base?.buffer[0]?.length ?? tabConfigs.layer.cols;
    const rows = base?.buffer.length ?? tabConfigs.layer.rows;
    let buffer = createBuffer(cols, rows);
    buffer = writeString(
      buffer,
      Math.max(0, Math.floor(cols / 2)),
      Math.max(0, Math.floor(rows / 2)),
      item.preview,
      7,
      0,
    );
    checkpointComposedLayers();
    const layer = layerComposer.createLayer({ name: item.label, buffer });
    selectedComposedLayerId.value = layer.id;
    renderComposedLayers();
  }));
}

function exportCharacterCatalogue(): void {
  const catalogueDocument = serializeCharacterCatalogue(glyphCatalogue.value);
  const blob = new Blob([JSON.stringify(catalogueDocument, null, 2)], { type: "application/json" });
  const url = URL.createObjectURL(blob);
  const anchor = document.createElement("a");
  anchor.href = url;
  anchor.download = "ucode-character-catalogue-v1.json";
  anchor.click();
  URL.revokeObjectURL(url);
}

function importCharacterCatalogue(event: Event): void {
  const input = event.target as HTMLInputElement;
  const file = input.files?.[0];
  input.value = "";
  if (!file) return;
  const reader = new FileReader();
  reader.onload = () => {
    try {
      const imported = deserializeCharacterCatalogue(JSON.parse(String(reader.result)));
      const merged = new Map(glyphCatalogue.value.map((item) => [item.id, item]));
      for (const item of imported) merged.set(item.id, item);
      glyphCatalogue.value = [...merged.values()];
      loadGlyphInspector();
    } catch (error) {
      console.error("Character catalogue import failed", error);
    }
  };
  reader.readAsText(file);
}

/* ─── Common ──────────────────────────────────────────────────────── */
function clearGrid() {
  activeCanvas?.clear();
}
</script>

<style scoped>
/* ─── uCode bridge chrome: compact USX controls around GridCore ───── */
.gridcore-surface {
  min-width: 0;
  overflow: hidden;
}

.gridcore-surface :deep(.surface-tab-nav) {
  min-width: 0;
  min-height: var(--gridcore-toolbar-min-height);
  padding: var(--gridcore-toolbar-padding-y) var(--gridcore-toolbar-padding-x);
  overflow-x: auto;
  scrollbar-width: thin;
}

.gridcore-surface :deep(button),
.gridcore-surface :deep(a) {
  box-shadow: none;
}

.gridcore-surface :deep(.surface-tab-nav__link) {
  min-height: var(--gridcore-toolbar-min-height);
  padding: var(--gridcore-space-xs) var(--gridcore-space-sm);
  gap: var(--gridcore-control-inline-gap);
  font-size: var(--gridcore-font-size-md);
  line-height: var(--gridcore-line-height-tight);
}

.gridcore-surface :deep(.surface-tab-nav__icon) {
  width: var(--gridcore-tool-btn-size);
  height: var(--gridcore-tool-btn-size);
  font-size: var(--gridcore-font-size-lg);
}

.gridcore-surface :deep(.surface-tab-nav__icon .material-symbols-outlined) {
  font-size: var(--gridcore-font-size-lg);
}

.gridcore-surface :deep(.surface-tab-nav__actions) {
  position: sticky;
  right: 0;
  gap: var(--gridcore-actions-gap);
  padding-left: var(--gridcore-space-sm);
  background: var(--gridcore-color-surface);
}

.gridcore-surface :deep(.surface-tab-nav__toggle) {
  width: var(--gridcore-tool-btn-size);
  height: var(--gridcore-tool-btn-size);
  padding: var(--gridcore-space-xs);
  font-size: var(--gridcore-font-size-lg);
}

/* ─── Single-canvas viewport ────────────────────────────────────── */
.ucode-viewport {
  flex: 1;
  min-width: 0;
  min-height: 0;
  display: flex;
  align-items: center;
  justify-content: center;
  overflow: auto;
  padding: 2%;
  background: var(--gridcore-palette-0);
}
/* Terminal: wider C64-style border (darker blue bezel around the grid). */
.ucode-viewport--terminal {
  padding: 4%;
  background: var(--usx-color-primary);
}
.ucode-viewport gridui-canvas {
  flex-shrink: 0;
}
.layer-advanced {
  width: 100%;
  padding: 8px 0;
  border-top: var(--gridcore-border);
  color: var(--gridcore-color-text-muted);
  font-size: var(--gridcore-font-size-xs);
}
.layer-advanced summary {
  cursor: pointer;
  user-select: none;
}
.layer-advanced[open] summary {
  margin-bottom: 8px;
}
.terminal-input-capture {
  position: absolute;
  width: 1px;
  height: 1px;
  padding: 0;
  opacity: 0;
  pointer-events: none;
  resize: none;
}

/* One prompt: the tab, its session and the read-only Depot state. */
.terminal-commands-bar {
  display: flex;
  flex-wrap: wrap;
  align-items: baseline;
  gap: 0.75rem;
  flex: 0 0 auto;
  padding: 0.4rem 0.5rem;
  font-size: 0.8rem;
  background: var(--usx-color-surface, #ffffff);
  border-bottom: 1px solid var(--usx-color-border, #d1d5db);
  color: var(--usx-color-on-surface-muted, #6b7280);
  position: relative;
  z-index: 1;
}

.terminal-commands-bar__title {
  font-weight: 600;
  letter-spacing: 0.01em;
  color: var(--usx-color-on-surface, inherit);
}

.terminal-commands-bar__depot {
  margin-left: auto;
  padding: 0.05rem 0.45rem;
  border-radius: 999px;
  border: 1px solid var(--usx-color-border, #d1d5db);
  font-variant-numeric: tabular-nums;
}

.terminal-commands-bar__return {
  padding: 0.1rem 0.5rem;
  border-radius: 999px;
  border: 1px solid var(--usx-color-border, #d1d5db);
  background: var(--usx-color-surface-variant, transparent);
  color: var(--usx-color-on-surface, inherit);
  font: inherit;
  cursor: pointer;
}

.terminal-commands-bar__return:hover {
  background: var(--usx-color-surface-hover, transparent);
}

.terminal-commands-bar__depot.is-degraded {
  border-color: var(--usx-color-warning, #b45309);
  color: var(--usx-color-warning, #b45309);
}

.terminal-commands-bar__depot.is-unavailable {
  border-color: var(--usx-color-danger, #b91c1c);
  color: var(--usx-color-danger, #b91c1c);
}

/* ─── View-integrated panels and controls ──────────────────────── */
.asset-panel {
  position: absolute;
  inset: 0 0 0 auto;
  z-index: 5;
  width: min(var(--gridcore-sidebar-width), 34vw);
  display: flex;
  flex-direction: column;
  align-items: stretch;
  gap: var(--gridcore-space-xs);
  padding: var(--gridcore-space-md);
  overflow: auto;
  background: var(--gridcore-color-surface);
  border-left: var(--gridcore-border);
}
.surface__body:has(.asset-panel) .surface__canvas {
  margin-right: min(var(--gridcore-sidebar-width), 34vw);
}
.asset-panel__title {
  margin: 0 0 var(--gridcore-space-sm);
  font-size: var(--gridcore-font-size-md);
  color: var(--gridcore-color-text);
}
.asset-panel__section {
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  gap: var(--gridcore-space-xs);
  padding-bottom: var(--gridcore-space-sm);
  border-bottom: var(--gridcore-border);
}
.asset-panel__row {
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  gap: var(--gridcore-space-xs);
}
.asset-panel__pagination {
  justify-content: space-between;
}
.asset-panel__catalogue-grid {
  display: grid;
  grid-template-columns: repeat(6, minmax(0, 1fr));
  gap: var(--gridcore-space-1);
  min-height: 0;
  overflow-y: auto;
  overscroll-behavior: contain;
  padding-right: var(--gridcore-space-xs);
}
.asset-panel__catalogue-grid .sidebar-char-chip {
  min-height: 32px;
}
.australia-locator {
  position: absolute;
  z-index: 1;
  inset: var(--gridcore-space-xs) auto auto var(--gridcore-space-xs);
  display: grid;
  justify-items: center;
  padding: var(--gridcore-space-xs);
  gap: var(--gridcore-space-xs);
  font-size: var(--gridcore-font-size-xs);
}
.australia-locator__map {
  display: grid;
  place-items: center;
  width: 80px;
  height: 75px;
}
.world-gridline-control {
  display: flex;
  align-items: center;
  gap: var(--gridcore-space-xs);
}
.world-gridline-control > label {
  min-height: 0;
}
.world-gridline-control > select {
  min-height: 2rem;
  height: 2rem;
  width: auto;
  margin: 0;
  padding-block: 0;
  font-size: var(--gridcore-font-size-xs);
}
.world-layer-selector {
  gap: 0;
  border-block: var(--gridcore-border);
}
.world-layer-selector > .layer-row + .layer-row {
  border-top: var(--gridcore-border);
}
.layer-row {
  display: grid;
  grid-template-columns: auto auto minmax(0, 1fr) auto;
  align-items: center;
  gap: var(--gridcore-space-xs);
  width: 100%;
  min-height: 34px;
  padding: var(--gridcore-space-xs) var(--gridcore-space-sm);
  border: var(--gridcore-border);
  border-radius: var(--gridcore-radius-sm);
  color: var(--gridcore-color-text);
  background: var(--gridcore-color-background-alt);
  cursor: pointer;
  text-align: left;
}
.world-layer-selector > .layer-row {
  border: 0;
  border-radius: 0;
}
.layer-row.active {
  border-color: var(--gridcore-color-primary);
  background: var(--gridcore-selection-bg);
}
.layer-row__state {
  color: var(--gridcore-color-primary);
}
.layer-row__name {
  overflow: hidden;
  text-overflow: ellipsis;
  white-space: nowrap;
}
.layer-row__meta {
  font-size: var(--gridcore-font-size-xs);
  color: var(--gridcore-color-text-muted);
}
.asset-panel__search,
.asset-panel__select {
  width: 100%;
  min-height: var(--gridcore-control-height);
  padding: 0 var(--gridcore-space-sm);
  border: var(--gridcore-border);
  border-radius: var(--gridcore-radius-sm);
  color: var(--gridcore-color-text);
  background: var(--gridcore-color-background-alt);
  font: inherit;
}
.viewport-controls {
  position: fixed;
  z-index: var(--usx-zindex-chat-button, 100);
  --teletext-bubble-inset: var(--usx-spacing-lg, 16px);
  bottom: var(--teletext-bubble-inset);
  right: calc(var(--teletext-bubble-inset) + var(--usx-chat-bubble-button-size, 48px) + 8px);
  display: grid;
  grid-template-columns: repeat(3, auto);
  justify-items: end;
  gap: var(--gridcore-space-xs);
  width: max-content;
  margin: 0;
  max-width: min(calc(100% - 2 * var(--usx-spacing-lg, 16px)), 22rem);
  pointer-events: none;
}
@media (max-width: 768px) {
  .viewport-controls {
    --teletext-bubble-inset: var(--usx-spacing-md, 16px);
    --usx-chat-bubble-button-size: 48px;
  }
}
.viewport-controls > .layer-map-selector__btn {
  flex: none;
  width: auto;
  min-width: 0;
  margin: 0;
  padding: .25rem .65rem;
}
.viewport-controls button {
  pointer-events: auto;
}
.viewport-controls :is(.layer-map-selector__btn, .teletext-keypad__key) {
  min-height: 2.5rem;
  border: 1px solid var(--gridcore-color-primary);
  border-radius: 999px;
  color: var(--gridcore-color-on-primary);
  background: var(--gridcore-color-primary);
}
.viewport-controls > .layer-map-selector__btn {
  min-height: 2rem;
}
.viewport-controls > .teletext-controls-toggle {
  grid-column: 1 / -1;
  order: 1;
  display: grid;
  place-items: center;
  width: var(--usx-chat-bubble-button-size, 48px);
  height: var(--usx-chat-bubble-button-size, 48px);
  padding: 0;
  font-size: 1.15rem;
}
.viewport-controls .layer-map-selector__btn.active {
  color: var(--gridcore-color-primary);
  background: transparent;
}
.viewport-controls button:focus-visible {
  outline: 2px solid var(--gridcore-color-text);
  outline-offset: 2px;
}
.teletext-keypad {
  grid-column: 1 / -1;
  order: -1;
  display: grid;
  grid-template-columns: repeat(4, minmax(0, 1fr));
  gap: var(--gridcore-space-xs);
  width: min(11rem, 70vw);
}
.teletext-keypad__display {
  grid-column: 1 / -1;
  min-height: 1.75rem;
  display: flex;
  align-items: center;
  justify-content: center;
  color: var(--gridcore-color-primary);
  background: var(--gridcore-palette-0);
  border: var(--gridcore-border);
  font-family: var(--gridcore-font-family-mono);
  letter-spacing: 0.12em;
}
.teletext-keypad__key {
  min-height: 2.5rem;
  margin: 0;
  padding: .2rem;
  color: var(--gridcore-color-text);
  background: var(--gridcore-color-background-alt);
  border: var(--gridcore-border);
  border-radius: var(--gridcore-radius-sm);
  cursor: pointer;
  font: var(--gridcore-font-weight-semibold) var(--gridcore-font-size-md)
    var(--gridcore-font-family-mono);
}
.teletext-keypad__key:hover,
.teletext-keypad__key:focus-visible {
  color: var(--gridcore-color-primary);
  border-color: var(--gridcore-color-primary);
}
.teletext-keypad__key--wide {
  grid-column: span 2;
}
.teletext-graphics-controls {
  grid-column: 1 / -1;
  order: -1;
  display: grid;
  grid-template-columns: repeat(2, minmax(0, 1fr));
  gap: var(--gridcore-space-sm);
  width: min(20rem, 82vw);
  max-height: min(20rem, 48vh);
  pointer-events: auto;
  overflow-y: auto;
}
.teletext-control-group {
  display: flex;
  flex-direction: column;
  gap: var(--gridcore-space-xs);
  min-width: 0;
}
.teletext-control-group--stamps {
  grid-column: 1 / -1;
}
.teletext-control-group__title {
  color: var(--gridcore-color-text-muted);
  font: var(--gridcore-font-weight-semibold) var(--gridcore-font-size-xs)
    var(--gridcore-font-family-mono);
  text-transform: uppercase;
  letter-spacing: 0.08em;
}
.teletext-control-group__grid {
  display: grid;
  grid-template-columns: repeat(2, minmax(0, 1fr));
  gap: var(--gridcore-space-xs);
}
.teletext-control-group__grid--actions {
  grid-template-columns: repeat(2, minmax(0, 1fr));
}
.teletext-colour-grid {
  display: grid;
  grid-template-columns: repeat(4, minmax(2.5rem, 1fr));
  gap: var(--gridcore-space-xs);
}
.teletext-colour-key {
  min-height: 2.5rem;
  border: 2px solid transparent;
  border-radius: var(--gridcore-radius-sm);
  cursor: pointer;
}
.teletext-colour-key.active {
  border-color: var(--gridcore-palette-7);
  box-shadow: 0 0 0 2px var(--gridcore-color-primary);
}
.layer-map-selector__label {
  font-size: var(--gridcore-font-size-sm);
  color: var(--gridcore-color-text-muted);
  margin-right: var(--gridcore-space-xs);
}
.layer-map-selector__btn {
  padding: 2px 10px;
  font-size: var(--gridcore-font-size-sm);
  color: var(--gridcore-color-text);
  background: var(--gridcore-color-background-alt);
  border: var(--gridcore-border);
  border-radius: var(--gridcore-radius-sm);
  cursor: pointer;
}
.layer-map-selector__btn.active {
  color: var(--gridcore-color-surface);
  background: var(--gridcore-color-primary);
}

@media (max-width: 50em) {
  .asset-panel {
    width: min(42vw, 240px);
  }
  .surface__body:has(.asset-panel) .surface__canvas {
    margin-right: min(42vw, 240px);
  }
  .teletext-graphics-controls {
    grid-template-columns: 1fr;
    width: min(18rem, 82vw);
  }
  .teletext-control-group--stamps {
    grid-column: auto;
  }
}
/* ─── Pixel Editor Layout ───────────────────────────────────────── */
.pixel-editor-layout {
  display: flex;
  flex: 1;
  min-height: 0;
  overflow: hidden;
  gap: 0;
}

.pixel-editor-body {
  display: flex;
  flex: 1;
  min-height: 0;
  overflow: hidden;
}

.pixel-editor-main {
  flex: 1;
  display: flex;
  flex-direction: column;
  min-height: 0;
  overflow: hidden;
}

/* A cell handed over from the approvals matrix, waiting to be returned for review. */
.pixel-editor-handoff {
  display: flex;
  align-items: center;
  gap: 0.5rem;
  margin: 0.25rem 0 0.5rem;
  padding: 0.35rem 0.5rem;
  border: 1px solid var(--usx-color-border);
  border-radius: 0.375rem;
  background: var(--gridcore-color-surface);
}

.pixel-editor-handoff__note {
  flex: 1;
  min-width: 0;
  font-size: 0.75rem;
  color: var(--usx-color-text-muted);
}

/* ─── Pixel Toolbar (inside main content div) ───────────────────── */
.pixel-toolbar {
  display: flex;
  align-items: center;
  gap: var(--gridcore-toolbar-gap);
  padding: var(--gridcore-toolbar-padding-y) var(--gridcore-toolbar-padding-x);
  background: var(--gridcore-color-surface);
  border-bottom: var(--gridcore-border);
  border-radius: var(--gridcore-radius-md) var(--gridcore-radius-md) 0 0;
  flex-shrink: 0;
  min-height: var(--gridcore-toolbar-min-height);
  flex-wrap: nowrap;
}
.pixel-toolbar__dims {
  display: flex;
  align-items: center;
  gap: var(--gridcore-control-inline-gap);
}
.pixel-toolbar__label {
  font-size: var(--gridcore-font-size-xs);
  font-weight: var(--gridcore-font-weight-semibold);
  color: var(--gridcore-color-text-muted);
  text-transform: uppercase;
  height: var(--gridcore-control-height);
  display: inline-flex;
  align-items: center;
  justify-content: center;
}
.pixel-toolbar__input {
  width: var(--gridcore-control-input-width);
  height: var(--gridcore-control-height);
  padding: 0 var(--gridcore-control-input-pad-x);
  font-size: var(--gridcore-font-size-sm);
  font-family: var(--gridcore-font-family-mono);
  background: var(--gridcore-color-background-alt);
  color: var(--gridcore-color-text);
  border: var(--gridcore-border);
  border-radius: var(--gridcore-control-radius);
  text-align: center;
  line-height: var(--gridcore-control-height);
}
.pixel-toolbar__sep {
  font-size: var(--gridcore-font-size-md);
  color: var(--gridcore-color-text-muted);
  font-weight: var(--gridcore-font-weight-semibold);
  height: var(--gridcore-control-height);
  display: inline-flex;
  align-items: center;
  justify-content: center;
  line-height: 1;
}
.pixel-toolbar__palette {
  position: relative;
  display: flex;
  align-items: center;
  margin-left: auto;
  padding-left: var(--gridcore-control-divider-pad-left);
  border-left: var(--gridcore-border);
}

/* ─── Colour Picker Popover ─────────────────────────────────────── */
.pixel-colour-popover {
  position: absolute;
  top: 100%;
  right: 0;
  margin-top: var(--gridcore-popover-offset-y);
  display: grid;
  grid-template-columns: repeat(8, var(--gridcore-popover-cell-size));
  grid-template-rows: repeat(4, var(--gridcore-popover-cell-size));
  gap: var(--gridcore-popover-gap);
  padding: var(--gridcore-popover-padding);
  background: var(--gridcore-color-surface);
  border: var(--gridcore-border);
  border-radius: var(--gridcore-radius-md);
  box-shadow: var(--gridcore-popover-shadow);
  z-index: 100;
}
.pixel-colour-popover__swatch {
  width: var(--gridcore-popover-cell-size);
  height: var(--gridcore-popover-cell-size);
  border-radius: var(--gridcore-popover-radius);
  border: var(--gridcore-border);
  cursor: pointer;
  position: relative;
  flex-shrink: 0;
}
.pixel-colour-popover__swatch:hover {
  border-color: var(--gridcore-color-text-muted);
}
.pixel-colour-popover__swatch.fg-active {
  box-shadow: inset 0 0 0 var(--gridcore-active-ring-width)
    var(--gridcore-marker-fg-color);
}
.pixel-colour-popover__swatch.bg-active {
  box-shadow: inset 0 0 0 var(--gridcore-active-ring-width)
    var(--gridcore-marker-bg-color);
}
.pixel-colour-popover__swatch--empty {
  background-image:
    linear-gradient(45deg, var(--gridcore-checker-color) 25%, transparent 25%),
    linear-gradient(-45deg, var(--gridcore-checker-color) 25%, transparent 25%),
    linear-gradient(45deg, transparent 75%, var(--gridcore-checker-color) 75%),
    linear-gradient(-45deg, transparent 75%, var(--gridcore-checker-color) 75%);
  background-size: var(--gridcore-checker-size) var(--gridcore-checker-size);
  background-position:
    0 0,
    0 calc(var(--gridcore-checker-size) / 2),
    calc(var(--gridcore-checker-size) / 2)
      calc(var(--gridcore-checker-size) / -2),
    calc(var(--gridcore-checker-size) / -2) 0;
}
.pixel-colour-popover__swatch .colour-marker {
  position: absolute;
  font-size: var(--gridcore-marker-font-size);
  font-weight: var(--gridcore-font-weight-bold);
  line-height: 1;
  text-shadow: var(--gridcore-marker-shadow);
}
.pixel-colour-popover__swatch .colour-marker.fg {
  top: var(--gridcore-marker-offset-sm);
  left: var(--gridcore-marker-offset-md);
  color: var(--gridcore-marker-fg-color);
}
.pixel-colour-popover__swatch .colour-marker.bg {
  bottom: var(--gridcore-marker-offset-sm);
  right: var(--gridcore-marker-offset-md);
  color: var(--gridcore-marker-bg-color);
}
.pixel-toolbar__tools {
  display: flex;
  gap: var(--gridcore-control-inline-gap);
  padding: 0 var(--gridcore-control-segment-pad-x);
  border-left: var(--gridcore-border);
}
.pixel-toolbar__actions {
  display: flex;
  gap: var(--gridcore-actions-gap);
}
.pixel-tool-btn {
  width: var(--gridcore-tool-btn-size);
  height: var(--gridcore-tool-btn-size);
  display: flex;
  align-items: center;
  justify-content: center;
  background: transparent;
  border: var(--gridcore-border);
  border-radius: 0;
  color: var(--gridcore-color-text-muted);
  cursor: pointer;
  flex-shrink: 0;
}
.pixel-tool-btn:hover {
  color: var(--gridcore-color-text);
  background: var(--gridcore-color-background-alt);
}
.pixel-tool-btn.active {
  color: var(--gridcore-color-primary);
  border-color: var(--gridcore-color-primary);
  background: var(--gridcore-color-background-alt);
}
.pixel-toolbar__action-btn {
  height: 22px;
  padding: 0 10px;
  font-size: var(--gridcore-font-size-xs);
  font-weight: var(--gridcore-font-weight-semibold);
  background: var(--gridcore-color-background-alt);
  color: var(--gridcore-color-text-muted);
  border: var(--gridcore-border);
  border-radius: 0;
  cursor: pointer;
  white-space: nowrap;
  flex-shrink: 0;
  line-height: 22px;
}
.pixel-toolbar__action-btn:hover {
  color: var(--gridcore-color-text);
  border-color: var(--gridcore-color-text-muted);
}

.pixel-canvas-wrapper {
  touch-action: none;
  display: flex;
  align-items: center;
  justify-content: center;
  position: relative;
  background: var(--gridcore-color-background-alt);
  border-radius: var(--gridcore-radius-md);
  outline: none;
  padding: var(--gridcore-space-md);
  flex: 1;
  align-self: stretch;
  min-width: 0;
  min-height: 0;
  overflow: hidden;
}
.pixel-canvas-wrapper:focus {
  outline: var(--gridcore-focus-outline-width) solid
    var(--gridcore-color-primary);
  outline-offset: var(--gridcore-focus-outline-offset);
}

/* Overlay label floats over the top-left corner of the editing grid.
   It must be absolutely positioned — as an in-flow flex item it sits NEXT
   to the grid and steals width, shrinking the editing surface. */
.editor-section__label--overlay {
  position: absolute;
  top: var(--gridcore-space-sm);
  left: var(--gridcore-space-sm);
  z-index: 2;
  padding: 2px 8px;
  font-size: var(--gridcore-font-size-xs);
  font-family: var(--gridcore-font-family-mono);
  color: var(--gridcore-color-text-muted);
  background: var(--gridcore-color-background-alt);
  border: var(--gridcore-border);
  border-radius: var(--gridcore-radius-sm);
  pointer-events: none;
  user-select: none;
  white-space: nowrap;
}

/* ─── Grid Editor Layout ────────────────────────────────────────── */
.grid-editor-layout {
  display: flex;
  flex: 1;
  min-height: 0;
  overflow: hidden;
  gap: 0;
  background: var(--gridcore-color-background);
}
.grid-editor-main {
  flex: 1;
  display: flex;
  flex-direction: column;
  min-height: 0;
  overflow: hidden;
  gap: 0;
}

/* ─── Layer Editor (primary pane) ────────────────────────────────── */
.layer-editor-primary {
  flex: 1;
  display: flex;
  flex-direction: column;
  min-height: 0;
  overflow: hidden;
  padding: var(--gridcore-space-sm);
  background: var(--gridcore-color-background);
}
.layer-editor__dims {
  display: flex;
  align-items: center;
  gap: var(--gridcore-control-inline-gap);
}
.layer-editor__input {
  width: var(--gridcore-control-input-width);
  height: var(--gridcore-control-height);
  padding: 0 var(--gridcore-control-input-pad-x);
  font-size: var(--gridcore-font-size-sm);
  font-family: var(--gridcore-font-family-mono);
  background: var(--gridcore-color-background-alt);
  color: var(--gridcore-color-text);
  border: var(--gridcore-border);
  border-radius: var(--gridcore-control-radius);
  text-align: center;
  line-height: var(--gridcore-control-height);
}
.layer-editor__sep {
  font-size: var(--gridcore-font-size-md);
  color: var(--gridcore-color-text-muted);
  font-weight: var(--gridcore-font-weight-semibold);
  height: var(--gridcore-control-height);
  display: inline-flex;
  align-items: center;
  justify-content: center;
  line-height: 1;
}
.layer-editor__info {
  margin-left: auto;
  font-size: var(--gridcore-font-size-sm);
  font-family: var(--gridcore-font-family-mono);
  color: var(--gridcore-color-text-muted);
  opacity: 0.7;
  white-space: nowrap;
}
.grid-import-btn {
  align-self: flex-start;
}
.layer-editor__viewport {
  touch-action: none;
  flex: 1;
  display: flex;
  align-items: center;
  justify-content: center;
  overflow: auto;
  background: var(--gridcore-color-background-alt);
  border: var(--gridcore-border);
  border-top: none;
  border-radius: 0 0 var(--gridcore-radius-md) var(--gridcore-radius-md);
  outline: none;
}
.layer-editor__viewport:focus {
  outline: var(--gridcore-focus-outline-width) solid
    var(--gridcore-color-primary);
  outline-offset: var(--gridcore-focus-outline-offset);
}

/* ─── Layer Colour Picker Popover ────────────────────────────────── */
.editor-sidebar {
  width: var(--gridcore-sidebar-width);
  flex-shrink: 0;
  overflow-y: auto;
  border-left: var(--gridcore-border);
  background: var(--gridcore-color-surface);
  padding: var(--gridcore-sidebar-padding);
  display: flex;
  flex-direction: column;
  gap: var(--gridcore-space-md);
}
.sidebar-section {
  display: flex;
  flex-direction: column;
  gap: var(--gridcore-space-xs);
  flex-shrink: 0;
}
.sidebar-section--glyphs {
  /* The character catalogue is the final, expandable editor section. */
  min-height: 10rem;
}
.sidebar-tool-grid {
  display: flex;
  flex-wrap: wrap;
  gap: var(--gridcore-control-inline-gap);
}
.sidebar-tool-grid--frames {
  max-height: 7rem;
  overflow-y: auto;
}
.sidebar-action-grid {
  display: grid;
  grid-template-columns: repeat(2, minmax(0, 1fr));
  gap: var(--gridcore-sidebar-font-btn-gap);
}
.sidebar-meta,
.sidebar-range {
  font: var(--gridcore-font-size-xs) var(--gridcore-font-family-mono);
  color: var(--gridcore-color-text-muted);
}

/* ─── Software Library ─────────────────────────────────────────── */
.software-library-layout {
  flex: 1;
  min-width: 0;
  min-height: 0;
  display: flex;
  overflow: hidden;
  background: var(--gridcore-color-background);
}
.software-library-main {
  flex: 1;
  min-width: 0;
  overflow-y: auto;
  padding: clamp(1rem, 3vw, 2.5rem);
}
.software-library-header {
  display: flex;
  align-items: flex-start;
  justify-content: space-between;
  gap: var(--gridcore-space-md);
  margin-bottom: var(--gridcore-space-lg);
}
.software-library-header h2 {
  margin: var(--gridcore-space-xs) 0 0;
  color: var(--gridcore-color-text);
  font-size: clamp(1.25rem, 2.5vw, 2rem);
}
.software-library-refresh {
  flex: 0 0 auto;
}
.software-library-filters {
  display: grid;
  grid-template-columns: minmax(12rem, 1fr) minmax(9rem, 0.4fr) auto;
  align-items: end;
  gap: var(--gridcore-space-sm);
  margin-bottom: var(--gridcore-space-md);
}
.software-library-filters label {
  display: flex;
  flex-direction: column;
  gap: var(--gridcore-space-xs);
  color: var(--gridcore-color-text-muted);
  font: var(--gridcore-font-size-xs) var(--gridcore-font-family-mono);
  text-transform: uppercase;
}
.software-library-filters input,
.software-library-filters select {
  min-height: 2.35rem;
  padding: 0 var(--gridcore-space-sm);
  color: var(--gridcore-color-text);
  background: var(--gridcore-color-background-alt);
  border: var(--gridcore-border);
  border-radius: 0;
  font: var(--gridcore-font-size-sm) var(--gridcore-font-family-mono);
}
.software-library-result-count {
  padding-bottom: 0.6rem;
  color: var(--gridcore-color-text-muted);
  font: var(--gridcore-font-size-xs) var(--gridcore-font-family-mono);
  white-space: nowrap;
}
.software-title-card {
  align-items: flex-start;
  gap: var(--usx-spacing-xs);
  color: var(--usx-color-on-surface);
  text-align: left;
  white-space: normal;
  margin: 0;
}
.software-title-card__top,
.software-library-heading {
  display: flex;
  align-items: center;
  gap: var(--usx-spacing-sm);
}
.software-title-card__top {
  width: 100%;
  justify-content: space-between;
}
.software-title-card__top > .u-icon {
  padding: var(--usx-spacing-xs);
  border-radius: var(--usx-radius-sm);
  color: var(--usx-color-primary);
  background: color-mix(in srgb, var(--usx-color-primary) 12%, transparent);
}
.software-title-card:hover,
.software-title-card:focus-visible,
.software-title-card.selected {
  border-color: var(--gridcore-color-primary);
}
.software-title-card.selected {
  box-shadow: inset 0 0 0 1px var(--gridcore-color-primary);
}
.software-title-card strong {
  font-size: var(--gridcore-font-size-lg);
}
.software-title-card p {
  margin: var(--gridcore-space-xs) 0;
  color: var(--gridcore-color-text-muted);
  line-height: 1.45;
}
.software-title-card__status {
  padding: 0.15rem 0.45rem;
  color: var(--gridcore-color-text-muted);
  border: var(--gridcore-border);
  font: var(--gridcore-font-size-xs) var(--gridcore-font-family-mono);
  text-transform: uppercase;
}
.software-title-card__status--configured,
.software-title-card__status--verified,
.software-title-card__status--enhanced,
.software-title-card__status--release {
  color: var(--gridcore-color-primary);
  border-color: var(--gridcore-color-primary);
}
.software-title-card__meta,
.software-library-message {
  color: var(--gridcore-color-text-muted);
  font: var(--gridcore-font-size-xs) var(--gridcore-font-family-mono);
}
.software-library-message--error {
  color: var(--gridcore-color-danger);
}
.software-library-sidebar__title {
  margin: 0;
  color: var(--gridcore-color-text);
}
.software-capsule-facts {
  display: flex;
  flex-direction: column;
  gap: var(--gridcore-space-xs);
  margin: 0;
}
.software-capsule-facts div {
  display: flex;
  justify-content: space-between;
  gap: var(--gridcore-space-sm);
  border-bottom: var(--gridcore-border);
  padding-bottom: var(--gridcore-space-xs);
}
.software-capsule-facts dt {
  color: var(--gridcore-color-text-muted);
}
.software-capsule-facts dd {
  margin: 0;
  color: var(--gridcore-color-text);
  text-align: right;
}
.software-chip-row {
  display: flex;
  flex-wrap: wrap;
  gap: var(--gridcore-space-xs);
}
.software-chip {
  padding: 0.2rem 0.4rem;
  color: var(--gridcore-color-text-muted);
  background: var(--gridcore-color-background-alt);
  border: var(--gridcore-border);
  font-size: var(--gridcore-font-size-xs);
}
.software-library-launch {
  margin-top: auto;
}
.software-library-lifecycle {
  display: grid;
  grid-template-columns: repeat(2, minmax(0, 1fr));
  gap: var(--gridcore-space-xs);
}
.software-library-details {
  padding: var(--gridcore-space-sm) 0;
}
.software-library-details summary {
  color: var(--gridcore-color-text);
  cursor: pointer;
  font: var(--gridcore-font-size-xs) var(--gridcore-font-family-mono);
  text-transform: uppercase;
}
.software-library-details pre {
  max-height: 18rem;
  margin: var(--gridcore-space-sm) 0 0;
  padding: var(--gridcore-space-sm);
  overflow: auto;
  color: var(--gridcore-color-text-muted);
  background: var(--gridcore-color-background-alt);
  border: var(--gridcore-border);
  font: 0.7rem/1.45 var(--gridcore-font-family-mono);
  white-space: pre-wrap;
}
.software-library-details article + article {
  margin-top: var(--gridcore-space-md);
}
.software-evidence-hash {
  display: block;
  margin-top: var(--gridcore-space-sm);
  overflow-wrap: anywhere;
  color: var(--gridcore-color-text-muted);
  font-size: 0.65rem;
}
.software-media-guide p,
.software-media-guide ol {
  color: var(--gridcore-color-text-muted);
  font-size: var(--gridcore-font-size-xs);
  line-height: 1.45;
}
@media (max-width: 50em) {
  .software-library-layout {
    flex-direction: column;
    overflow-y: auto;
  }
  .software-library-main {
    flex: none;
    overflow: visible;
  }
  .software-library-sidebar {
    width: 100%;
    max-height: none;
    border-left: none;
    border-top: var(--gridcore-border);
  }
  .software-library-filters {
    grid-template-columns: 1fr;
  }
  .software-library-result-count {
    padding-bottom: 0;
  }
}
.sidebar-range {
  display: flex;
  flex-direction: column;
  gap: var(--gridcore-space-xs);
}
.sidebar-title {
  font-size: var(--gridcore-sidebar-title-size);
  font-weight: var(--gridcore-font-weight-semibold);
  margin: 0;
  color: var(--gridcore-color-text-muted);
  text-transform: uppercase;
  letter-spacing: 0.08em;
}

/* Font mapping */
.sidebar-font-btns {
  display: flex;
  gap: var(--gridcore-sidebar-font-btn-gap);
}
.sidebar-font-btn {
  flex: 1;
  padding: var(--gridcore-sidebar-font-btn-padding-y) var(--gridcore-space-xs);
  border: var(--gridcore-border);
  background: var(--gridcore-color-surface);
  color: var(--gridcore-color-text);
  cursor: pointer;
  border-radius: var(--gridcore-control-radius);
  font-size: var(--gridcore-sidebar-font-btn-size);
  font-family: var(--gridcore-font-family-mono);
  transition:
    background var(--gridcore-transition-fast),
    border-color var(--gridcore-transition-fast);
}
.sidebar-font-btn:hover {
  background: var(--gridcore-hover-bg);
  border-color: var(--gridcore-color-primary);
}
.sidebar-font-btn.active {
  background: var(--gridcore-color-primary);
  color: var(--gridcore-color-on-primary);
  border-color: var(--gridcore-color-primary);
}

/* Font character grid */
.sidebar-font-chars {
  flex: 1;
  min-height: 140px;
  overflow-y: auto;
}
.sidebar-chars-group {
  display: flex;
  flex-direction: column;
  gap: var(--gridcore-space-xs);
}
.sidebar-chars-group + .sidebar-chars-group {
  margin-top: var(--gridcore-space-sm);
}
.sidebar-chars-caption {
  font-size: var(--gridcore-font-size-xs);
  font-weight: var(--gridcore-font-weight-semibold);
  color: var(--gridcore-color-text-muted);
  text-transform: uppercase;
  letter-spacing: 0.08em;
}
.sidebar-chars-grid {
  display: grid;
  grid-template-columns: repeat(
    var(--gridcore-sidebar-char-columns),
    minmax(0, 1fr)
  );
  gap: var(--gridcore-sidebar-char-gap);
}
.sidebar-char-chip {
  position: relative;
  display: flex;
  align-items: center;
  justify-content: center;
  width: 100%;
  height: 24px;
  min-width: 0;
  min-height: 0;
  margin: 0;
  padding: 0;
  border: var(--gridcore-border);
  border-radius: var(--gridcore-sidebar-char-radius);
  background: var(--gridcore-color-surface);
  color: var(--gridcore-color-text);
  cursor: pointer;
  font-family: var(--gridcore-font-family-mono);
  font-size: var(--gridcore-sidebar-char-font-size);
  transition:
    background var(--gridcore-transition-fast),
    border-color var(--gridcore-transition-fast);
}
.sidebar-char-chip:hover {
  background: var(--gridcore-hover-bg);
  border-color: var(--gridcore-color-primary);
}

/* Footprint badge: the sub-cell size the stamp will write, so the chip and the
   click cannot disagree. */
.sidebar-char-badge {
  position: absolute;
  right: 1px;
  bottom: 0;
  font: 8px/1 ui-monospace, monospace;
  color: var(--gridcore-color-dim, #888);
  pointer-events: none;
}
.sidebar-char-chip.selected {
  border-color: var(--gridcore-color-primary);
  background: var(--gridcore-selection-bg);
}
.catalogue-bitmap {
  display: grid;
  width: 18px;
  height: 18px;
  gap: 0;
}
.catalogue-bitmap i {
  min-width: 0;
  min-height: 0;
  background: transparent;
}
.catalogue-bitmap i.active {
  background: currentColor;
}

/* Sidebar colour swatches (Pixel tab) */
.sidebar-colour-swatch {
  position: relative;
}
.sidebar-colour-swatch.fg-active {
  box-shadow: inset 0 0 0 2px var(--usx-color-on-surface);
  border-color: var(--usx-color-on-surface);
}
.sidebar-colour-swatch .colour-marker.fg {
  position: absolute;
  top: 2px;
  right: 2px;
  font-size: 10px;
  line-height: 1;
  color: var(--usx-color-on-surface);
  text-shadow: 0 0 2px var(--gridcore-palette-0);
}

/* Sidebar helper text */
.sidebar-help {
  margin: 0;
  font-size: var(--gridcore-font-size-xs);
  color: var(--gridcore-color-text-muted);
  line-height: 1.5;
}

/* Canvas character preview */
.sidebar-char-preview {
  display: flex;
  flex-direction: column;
  align-items: center;
  justify-content: center;
  min-height: var(--gridcore-sidebar-preview-min-height);
  background: var(--gridcore-color-background-alt);
  border-radius: var(--gridcore-radius-sm);
  padding: var(--gridcore-space-xs);
  border: var(--gridcore-border);
}

/* Character input */
.sidebar-char-row {
  display: flex;
  gap: var(--gridcore-space-xs);
  align-items: center;
}
.sidebar-char-input {
  width: var(--gridcore-sidebar-char-input-width);
  text-align: center;
  font-size: var(--gridcore-sidebar-char-input-size);
  font-family: var(--gridcore-font-family-mono);
  padding: var(--gridcore-space-xs);
  border: var(--gridcore-border);
  border-radius: var(--gridcore-radius-sm);
  background: var(--gridcore-color-surface);
  color: var(--gridcore-color-text);
}
.sidebar-char-code {
  font-size: var(--gridcore-font-size-xs);
  font-family: var(--gridcore-font-family-mono);
  color: var(--gridcore-color-text-muted);
}

/* Colour markers */
.colour-marker {
  position: absolute;
  font-size: var(--gridcore-marker-font-size);
  font-weight: var(--gridcore-font-weight-bold);
  font-family: var(--gridcore-font-family-mono);
  line-height: 1;
  padding: var(--gridcore-marker-pad-y) var(--gridcore-marker-pad-x);
  border-radius: var(--gridcore-sidebar-char-radius);
  pointer-events: none;
}
.colour-marker.fg {
  top: var(--gridcore-marker-offset-sm);
  left: var(--gridcore-marker-offset-sm);
  background: var(--gridcore-marker-fg-bg);
  color: var(--gridcore-marker-fg-color);
}
.colour-marker.bg {
  bottom: var(--gridcore-marker-offset-sm);
  right: var(--gridcore-marker-offset-sm);
  background: var(--gridcore-marker-bg-bg);
  color: var(--gridcore-marker-bg-color);
}

/* Layer Composer prose stub */
.layer-composer-prose {
  max-width: var(--gridcore-prose-width);
  margin: var(--gridcore-space-xl) auto;
  padding: var(--gridcore-space-xl);
}
.layer-composer-prose h2 {
  font-size: var(--gridcore-prose-heading-size);
  margin: 0 0 var(--gridcore-space-md);
  color: var(--gridcore-color-text);
}
.layer-composer-prose p {
  margin: 0 0 var(--gridcore-space-md);
  color: var(--gridcore-color-text);
  line-height: var(--gridcore-line-height-body);
}
.layer-composer-prose ul {
  margin: 0;
  padding-left: var(--gridcore-space-lg);
}
.layer-composer-prose a {
  color: var(--gridcore-color-primary);
  text-decoration: underline;
}

/* ─── Shared ────────────────────────────────────────────────────── */
.ucode-info {
  font-size: var(--gridcore-font-size-sm);
  color: var(--gridcore-color-text-muted);
  font-family: var(--gridcore-font-family-mono);
  margin-left: var(--gridcore-space-xs);
  white-space: nowrap;
}
.surface-tab-nav__action-btn {
  display: inline-flex;
  align-items: center;
  justify-content: center;
  width: var(--gridcore-tool-btn-size);
  height: var(--gridcore-tool-btn-size);
  min-width: var(--gridcore-tool-btn-size);
  min-height: var(--gridcore-tool-btn-size);
  padding: 0;
  border: none;
  background: transparent;
  color: var(--gridcore-color-text-muted);
  cursor: pointer;
  border-radius: var(--gridcore-radius-sm);
  transition:
    color var(--gridcore-transition-fast),
    background var(--gridcore-transition-fast);
  -webkit-appearance: none;
  appearance: none;
  flex-shrink: 0;
}
.surface-tab-nav__action-btn:hover {
  color: var(--gridcore-color-primary);
  background: var(--gridcore-hover-bg);
}
.surface-tab-nav__action-btn:active {
  color: var(--gridcore-color-primary-active);
}
.surface-tab-nav__action-btn .u-icon {
  font-size: var(--gridcore-font-size-lg);
}

/* ─── Viewport preset floating popover ────────────────────────── */
.ucode-actions-spacer {
  flex: 1;
}
.surface__body,
.grid-editor-layout,
.pixel-editor-layout {
  position: relative;
}

/* The canvas wrapper must be a flex container so the viewport (flex:1)
   stretches to fill the available output-panel height. Without this the
   viewport collapses to the grid's intrinsic size and the grid can never
   grow to fit the window. */
.surface__body,
.surface__canvas {
  display: flex;
  flex-direction: column;
  flex: 1;
  min-width: 0;
  min-height: 0;
}
.surface__canvas {
  position: relative;
  overflow: hidden;
  /* Reserve the floating assistant button's corner: authored grids, the
     Teletext clock and status bar must never sit under it. */
  padding: 0 var(--usx-chat-bubble-clearance, 4.5rem)
    var(--usx-chat-bubble-clearance, 4.5rem) 0;
}
.surface__canvas--teletext {
  padding: 0;
}
.editor-prose-layout {
  display: grid;
  grid-template-columns: minmax(0, 1fr) minmax(14rem, 20rem);
  grid-template-rows: minmax(0, 1fr);
  min-width: 0;
  gap: 0;
}
.editor-prose-layout > :is(.editor-sidebar, .asset-panel--glyphs) {
  width: auto;
  min-width: 0;
  gap: .55rem;
  padding: .65rem .75rem;
}
.editor-prose-layout .sidebar-section {
  gap: .3rem;
}
.editor-prose-layout :is(.sidebar-tool-grid, .sidebar-action-grid, .asset-panel__row) {
  gap: .25rem;
}
.editor-prose-layout .sidebar-action-grid {
  grid-template-columns: repeat(auto-fit, minmax(4rem, 1fr));
}
.editor-prose-layout :is(.pixel-tool-btn, .sidebar-font-btn, .layer-map-selector__btn, .asset-panel__search, .asset-panel__select, .layer-editor__input, .sidebar-char-input) {
  min-height: 2rem;
  height: 2rem;
  margin: 0;
  padding-block: 0;
  line-height: 1.2;
}
.editor-prose-layout .pixel-tool-btn {
  width: 2rem;
  padding-inline: 0;
}
.editor-prose-layout .sidebar-help {
  margin-block: .2rem;
}
.editor-prose-layout input[type="range"] {
  margin-block: 0;
}
.grid-toolstrip,
.grid-toolstrip > div,
.grid-brush-controls {
  display: flex;
  align-items: center;
  flex-wrap: wrap;
  gap: .2rem;
}
.grid-toolstrip {
  gap: .35rem;
}
.grid-toolstrip .pixel-tool-btn {
  width: 1.5rem;
  min-width: 1.5rem;
  min-height: 1.75rem;
  height: 1.75rem;
}
.grid-toolstrip .pixel-tool-btn :deep(.u-icon) {
  font-size: 1rem;
}
.grid-tool-options {
  display: grid;
  grid-template-columns: repeat(2, minmax(0, 1fr));
  gap: .25rem .4rem;
}
.grid-tool-option {
  display: grid;
  align-content: start;
  gap: .15rem;
}
.grid-tool-option > label {
  min-height: 0;
  line-height: 1.2;
}
.grid-tool-size {
  grid-column: 1 / -1;
}
.grid-tool-size .layer-editor__input {
  width: 3.25rem;
}
.grid-tool-options .asset-panel__select {
  width: 100%;
}
.grid-brush-controls .sidebar-char-input {
  width: 1.75rem;
  min-width: 0;
}
.grid-brush-controls .sidebar-chars-grid {
  display: flex;
  flex-wrap: wrap;
  gap: .125rem;
}
.grid-brush-controls .sidebar-colour-swatch {
  width: 1rem;
  min-width: 1rem;
  height: 1.35rem;
  padding: 0;
}
.grid-editor-sidebar .grid-glyph-chip--square {
  aspect-ratio: 1;
  height: auto;
}
.grid-glyph-chip--square .catalogue-bitmap {
  width: min(100%, 1rem);
  height: auto;
  aspect-ratio: 1;
}
.grid-tool-options .asset-panel__select,
.grid-editor-sidebar .asset-panel__search {
  font-size: var(--gridcore-font-size-xs);
}
.grid-editor-sidebar .sidebar-meta {
  font-size: .65rem;
}
.editor-prose-layout--glyphs > .asset-panel--glyphs {
  grid-column: 2;
  grid-row: 1;
  position: static;
}
.editor-prose-layout--glyphs:has(.asset-panel) > .surface__canvas {
  grid-column: 1;
  grid-row: 1;
  margin: 0;
  padding: 0;
}
.editor-prose-layout--glyphs .ucode-viewport {
  align-items: flex-start;
  justify-content: flex-start;
}
@media (max-width: 700px) {
  .world-map-layout {
    display: grid;
    grid-template-rows: minmax(0, 1fr) auto;
    overflow: auto;
  }
  .world-map-layout > .asset-panel--layers {
    order: 1;
    position: static;
    width: auto;
    max-height: 11rem;
    padding: .5rem .75rem;
    border-left: 0;
    border-top: var(--gridcore-border);
  }
  .world-map-layout:has(.asset-panel--layers) > .surface__canvas {
    margin: 0;
    padding: 0;
  }
}
.glyph-canvas-frame {
  width: 100%;
  flex: none;
  min-width: 0;
}
.pixel-editor-body .sidebar-icon-actions {
  display: flex;
  flex-wrap: wrap;
  gap: .2rem;
}
.pixel-editor-body .pixel-frame-timing {
  display: flex;
  align-items: center;
  gap: .5rem;
  white-space: nowrap;
}
.pixel-editor-body .pixel-frame-timing input {
  flex: 1;
  min-width: 0;
  height: 1.5rem;
}
.editor-prose-layout .layer-editor__viewport {
  border: var(--gridcore-border);
  border-radius: var(--gridcore-radius-md);
}
@media (max-width: 700px) {
  .editor-prose-layout {
    grid-template-columns: minmax(0, 1fr) min(42%, 15rem);
  }
}

.preset-popover {
  position: absolute;
  top: 0;
  right: 0;
  left: auto;
  z-index: 10;
  max-height: 0;
  max-width: 100%;
  overflow: hidden;
  transition: max-height var(--gridcore-popover-transition);
}
.preset-popover.open {
  max-height: var(--gridcore-preset-popover-max-height);
}
.preset-popover__inner {
  display: flex;
  flex-direction: column;
  gap: var(--gridcore-preset-popover-gap);
  padding: var(--gridcore-space-xs);
  background: var(--gridcore-color-surface);
  border: var(--gridcore-border);
  border-radius: 0 0 var(--gridcore-radius-sm) var(--gridcore-radius-sm);
  box-shadow: var(--gridcore-preset-popover-shadow);
  min-width: var(--gridcore-preset-popover-min-width);
  max-width: 100%;
  max-height: var(--gridcore-preset-popover-max-height);
  overflow: auto;
}
.preset-popover__item {
  display: flex;
  align-items: center;
  justify-content: flex-end;
  gap: var(--gridcore-space-xs);
  width: 100%;
  padding: var(--gridcore-space-xs) var(--gridcore-space-sm);
  border: var(--gridcore-border-width) solid transparent;
  border-radius: var(--gridcore-radius-sm);
  background: transparent;
  color: var(--gridcore-color-text);
  cursor: pointer;
  font-size: var(--gridcore-font-size-sm);
  font-family: var(--gridcore-font-family-mono);
  white-space: nowrap;
  text-align: right;
  transition:
    background var(--gridcore-transition-fast),
    border-color var(--gridcore-transition-fast);
}
.preset-popover__item:hover {
  background: var(--gridcore-hover-bg);
  border-color: var(--gridcore-color-primary);
}
.preset-popover__item.active {
  border-color: var(--gridcore-color-primary);
  background: var(--gridcore-selection-bg-muted);
}
.preset-popover__dims {
  font-weight: var(--gridcore-font-weight-semibold);
}
.preset-popover__desc {
  color: var(--gridcore-color-text-muted);
}

@media (max-width: 50em) {
  .gridcore-surface :deep(.surface-tab-nav__label) {
    display: none;
  }

  .gridcore-surface :deep(.surface-tab-nav__link) {
    min-width: var(--gridcore-tool-btn-size);
    justify-content: center;
  }

  .preset-popover__item {
    justify-content: flex-start;
    text-align: left;
  }
}
/* Library is a desktop UI, rather than a terminal canvas. */
.software-library-layout { font-family: var(--usx-font-family-sans, system-ui, sans-serif); font-size: var(--usx-font-size-sm); background: var(--usx-color-background); }
.software-library-main { display: block; padding: var(--usx-spacing-md); }
.gridcore-tools { flex: 1; min-height: 0; min-width: 0; overflow: auto; box-sizing: border-box; }
.software-library-header { align-items: center; padding-bottom: var(--usx-spacing-sm); border-bottom: 1px solid var(--usx-color-border); margin-bottom: var(--usx-spacing-md); }
.software-library-header h2 { font-size: var(--usx-font-size-xl); line-height: 1.3; }
.software-library-refresh { display: inline-flex; align-items: center; gap: var(--usx-spacing-xs); width: auto; min-height: 32px; padding: 4px 10px; }
.software-library-filters { grid-template-columns: minmax(10rem, 1fr) minmax(8rem, 12rem) auto; align-items: center; }
.software-library-filters label { flex-direction: row; align-items: center; font: inherit; text-transform: none; margin: 0; }
.software-library-filters input, .software-library-filters select { min-width: 0; width: 100%; height: 32px; min-height: 32px; padding: 4px 8px; font: inherit; border-radius: var(--usx-radius-sm); box-shadow: none; }
.software-library-result-count { font: inherit; padding: 0; }
.software-title-card { font: inherit; justify-content: flex-start; min-height: 0; padding: var(--usx-spacing-md); }
.software-title-card strong { font-size: var(--usx-font-size-lg); }
.software-title-card__status { font: inherit; font-size: var(--usx-font-size-xs); text-transform: capitalize; border-radius: var(--usx-radius-sm); }
.software-library-sidebar { font: inherit; }
@media (max-width: 40rem) { .software-library-filters { grid-template-columns: 1fr; } .software-library-header { flex-wrap: wrap; } }
</style>
