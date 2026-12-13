    const components = __component_payload__;
    const relationships = __relationship_payload__;
    const evidence = __evidence_payload__;
    const initialView = __initial_view_payload__;
    const style = __style_config__;
    const colour = style.colours;
    const groups = style.lanes.map(([title, types]) => [title, new Set(types)]);
    const shapeOf = (type) => style.shapes[type] || style.shapes.default;
    const diagramInner = document.getElementById("diagram-inner");
    const root = document.getElementById("diagram-root");
    const coordX = document.getElementById("coord-x");
    const coordY = document.getElementById("coord-y");
    const layout = document.querySelector(".layout");
    const sidebar = document.getElementById("preview-sidebar");
    const sidebarToggle = document.getElementById("sidebar-toggle");
    const copyLinkButton = document.getElementById("copy-link");
    const resetViewButton = document.getElementById("reset-view");
    const exportMermaidButton = document.getElementById("export-mermaid");
    const exportHtmlButton = document.getElementById("export-html");
    const exportViewButton = document.getElementById("export-view");
    const exportJsonButton = document.getElementById("export-json");
    const zoomOutButton = document.getElementById("zoom-out");
    const zoomInButton = document.getElementById("zoom-in");
    const zoomResetButton = document.getElementById("zoom-reset");
    const zoomReadout = document.getElementById("zoom-readout");
    const shareStatus = document.getElementById("share-status");
    const inspectorPanel = document.getElementById("inspector-panel");
    const searchInput = document.getElementById("component-search");
    const hideLibrariesToggle = document.getElementById("toggle-hide-libraries");
    const hideDeliveryToggle = document.getElementById("toggle-hide-delivery");
    const componentButtons = Array.from(document.querySelectorAll(".component-item"));
    const typeButtons = Array.from(document.querySelectorAll(".type-filter"));
    const sourceButtons = Array.from(document.querySelectorAll(".source-filter"));
    const relationshipButtons = Array.from(document.querySelectorAll(".relationship-item"));
    const params = new URLSearchParams(window.location.search);
    const cloneSeedMap = (source) => new Map(Array.from(source.entries()).map(([id, node]) => [id, { ...node }]));
    const initialNodeSeeds = new Map((initialView.nodes || []).map((node) => [node.id, { ...node }]));
    let seededViewNodes = cloneSeedMap(initialNodeSeeds);
    let selectedComponentId = params.get("component");
    let activeTypeFilter = params.get("type");
    let activeSourceFilter = params.get("source");
    let selectedRelationshipKey = params.get("relationship");
    let isSidebarCollapsed = params.get("tools") === "0";
    hideLibrariesToggle.checked = params.get("hideLibraries") === "1";
    hideDeliveryToggle.checked = params.get("hideDelivery") === "1";
    let currentSvg = null;
    let layoutPositions = new Map();
    let renderCounter = 0;
    let dragState = null;
    let suppressNodeClick = false;
    let pendingRender = 0;
    const blueprintName = __blueprint_name_json__;
    const blueprintRootPath = __blueprint_root_json__;
    let statusTimer = null;
    let zoomLevel = Number.parseFloat(params.get("zoom") || "1");
    if (!Number.isFinite(zoomLevel) || zoomLevel <= 0) zoomLevel = 1;

    function setStatus(message) {
      shareStatus.textContent = message;
      if (statusTimer) window.clearTimeout(statusTimer);
      statusTimer = window.setTimeout(() => {
        shareStatus.textContent = "Ready";
      }, style.preview.status_ms);
    }

    function syncUrl() {
      const next = new URLSearchParams();
      if (selectedComponentId) next.set("component", selectedComponentId);
      if (selectedRelationshipKey) next.set("relationship", selectedRelationshipKey);
      if (activeTypeFilter) next.set("type", activeTypeFilter);
      if (activeSourceFilter) next.set("source", activeSourceFilter);
      if (searchInput.value.trim()) next.set("search", searchInput.value.trim());
      if (isSidebarCollapsed) next.set("tools", "0");
      if (hideLibrariesToggle.checked) next.set("hideLibraries", "1");
      if (hideDeliveryToggle.checked) next.set("hideDelivery", "1");
      if (Math.abs(zoomLevel - 1) > 0.001) next.set("zoom", zoomLevel.toFixed(2));
      const query = next.toString();
      const nextUrl = query ? (window.location.pathname + "?" + query) : window.location.pathname;
      window.history.replaceState(null, "", nextUrl);
    }

    function syncZoom() {
      const clamped = Math.min(style.preview.zoom.max, Math.max(style.preview.zoom.min, zoomLevel));
      zoomLevel = Math.round(clamped * 100) / 100;
      diagramInner.style.transform = "scale(" + zoomLevel + ")";
      zoomReadout.textContent = Math.round(zoomLevel * 100) + "%";
    }

    function syncCoordinateHud() {
      if (selectedComponentId && layoutPositions.has(selectedComponentId)) {
        const position = layoutPositions.get(selectedComponentId);
        coordX.textContent = String(position.x);
        coordY.textContent = String(position.y);
        return;
      }
      coordX.textContent = "-";
      coordY.textContent = "-";
    }

    function syncSidebarState() {
      sidebar.hidden = isSidebarCollapsed;
      layout.classList.toggle("is-sidebar-collapsed", isSidebarCollapsed);
      sidebarToggle.textContent = isSidebarCollapsed ? "Show Tools" : "Hide Tools";
      sidebarToggle.setAttribute("aria-expanded", String(!isSidebarCollapsed));
    }

    function renderInspector(component, relationship) {
      if (relationship) {
        const source = components.find((item) => item.id === relationship.source);
        const target = components.find((item) => item.id === relationship.target);
        inspectorPanel.innerHTML = `
          <h3 class="inspector-title">${escapeHtml(source ? source.name : relationship.source)} → ${escapeHtml(target ? target.name : relationship.target)}</h3>
          <p class="inspector-subtitle">${escapeHtml(relationship.label)}</p>
          <dl class="inspector-meta">
            <div><dt>Source</dt><dd>${escapeHtml(relationship.source)}</dd></div>
            <div><dt>Target</dt><dd>${escapeHtml(relationship.target)}</dd></div>
            <div><dt>Type</dt><dd>${escapeHtml(relationship.type)}</dd></div>
            <div><dt>Evidence</dt><dd>${escapeHtml(relationship.metadata && relationship.metadata.source_path ? relationship.metadata.source_path : "Unknown")}</dd></div>
          </dl>
        `;
        return;
      }
      if (!component) {
        inspectorPanel.innerHTML = '<p class="inspector-empty">Select a component to inspect its metadata and relationships.</p>';
        return;
      }
      const outgoing = relationships.filter((relationship) => relationship.source === component.id);
      const incoming = relationships.filter((relationship) => relationship.target === component.id);
      const supportingEvidence = evidence.filter((item) => item.details && item.details.component_id === component.id);
      const layoutPosition = layoutPositions.get(component.id) || null;
      const metadata = component.metadata && Object.keys(component.metadata).length ? JSON.stringify(component.metadata, null, 2) : "None";
      const relationshipMarkup = (items, direction) => {
        if (!items.length) return '<p class="inspector-empty">None</p>';
        return `<ul class="inspector-list">${items.map((item) => `
          <li>
            <strong>${escapeHtml(direction === "out" ? item.target : item.source)}</strong>
            <span>${escapeHtml(item.label)}</span>
            <code>${escapeHtml(item.metadata && item.metadata.source_path ? item.metadata.source_path : "Unknown source")}</code>
          </li>
        `).join("")}</ul>`;
      };
      const evidenceMarkup = supportingEvidence.length
        ? `<ul class="inspector-list">${supportingEvidence.map((item) => `
            <li>
              <strong>${escapeHtml(item.kind)}</strong>
              <code>${escapeHtml(item.source_path)}</code>
            </li>
          `).join("")}</ul>`
        : '<p class="inspector-empty">No direct evidence entries recorded.</p>';
      inspectorPanel.innerHTML = `
        <h3 class="inspector-title">${escapeHtml(component.name)}</h3>
        <p class="inspector-subtitle">${escapeHtml(component.type)}${component.technology ? ` · ${escapeHtml(component.technology)}` : ""}</p>
        <dl class="inspector-meta">
          <div><dt>Source</dt><dd>${escapeHtml(component.source_path || "Unknown")}</dd></div>
          <div><dt>Tags</dt><dd>${escapeHtml(component.tags.length ? component.tags.join(", ") : "None")}</dd></div>
          <div><dt>Outgoing</dt><dd>${outgoing.length}</dd></div>
          <div><dt>Incoming</dt><dd>${incoming.length}</dd></div>
          <div><dt>Layout</dt><dd>${layoutPosition ? `x=${layoutPosition.x}, y=${layoutPosition.y}` : "Not captured"}</dd></div>
          <div><dt>Metadata</dt><dd><pre class="render-error" style="margin:0; background:${colour.code_background}; color:${colour.code_text}; border-color:${colour.frame_border};">${escapeHtml(metadata)}</pre></dd></div>
        </dl>
        <section class="inspector-section">
          <h4>Outgoing</h4>
          ${relationshipMarkup(outgoing, "out")}
        </section>
        <section class="inspector-section">
          <h4>Incoming</h4>
          ${relationshipMarkup(incoming, "in")}
        </section>
        <section class="inspector-section">
          <h4>Evidence</h4>
          ${evidenceMarkup}
        </section>
      `;
    }

    function escapeHtml(value) {
      return String(value)
        .replace(/&/g, "&amp;")
        .replace(/</g, "&lt;")
        .replace(/>/g, "&gt;")
        .replace(/"/g, "&quot;");
    }

    function nodeMap() {
      const map = new Map();
      if (!currentSvg) return map;
      currentSvg.querySelectorAll("g.node").forEach((node) => {
        if (node.dataset.componentId) map.set(node.dataset.componentId, node);
      });
      return map;
    }

    function edgeElementsFor(componentId) {
      if (!currentSvg) return { edges: [], labels: [] };
      const edgePaths = Array.from(currentSvg.querySelectorAll("g.edgePath"));
      const edgeLabels = Array.from(currentSvg.querySelectorAll("g.edgeLabel"));
      return {
        edges: edgePaths.filter((edge) => edge.dataset.source === componentId || edge.dataset.target === componentId),
        labels: edgeLabels.filter((label) => label.dataset.source === componentId || label.dataset.target === componentId),
      };
    }

    function filteredComponents() {
      const searchTerm = searchInput.value.trim().toLowerCase();
      return components.filter((component) => {
        const matchesSearch = !searchTerm || `${component.name} ${component.type} ${component.technology} ${component.source_path}`.toLowerCase().includes(searchTerm);
        const matchesType = !activeTypeFilter || component.type === activeTypeFilter;
        const matchesSource = !activeSourceFilter || component.tags.includes(activeSourceFilter);
        const matchesLibraries = !hideLibrariesToggle.checked || !style.preview_filters.libraries.includes(component.type);
        const matchesDelivery = !hideDeliveryToggle.checked || !style.preview_filters.delivery.includes(component.type);
        return matchesSearch && matchesType && matchesSource && matchesLibraries && matchesDelivery;
      });
    }

    function filteredComponentIds() {
      return new Set(filteredComponents().map((component) => component.id));
    }

    function visibleRelationships() {
      const visibleIds = filteredComponentIds();
      return relationships.filter((relationship) => visibleIds.has(relationship.source) && visibleIds.has(relationship.target));
    }

    function visibleEvidence() {
      const visibleIds = filteredComponentIds();
      return evidence.filter((item) => {
        const componentId = item.details && item.details.component_id;
        return !componentId || visibleIds.has(componentId);
      });
    }

    function buildGraphDefinition() {
      const visibleComponents = filteredComponents();
      const visibleIds = new Set(visibleComponents.map((component) => component.id));
      const visibleRelationshipsList = relationships.filter((relationship) => visibleIds.has(relationship.source) && visibleIds.has(relationship.target));
      const lines = ["graph TD"];
      const groupedIds = new Set();

      for (const [title, componentTypes] of groups) {
        const members = visibleComponents
          .filter((component) => componentTypes.has(component.type))
          .sort((left, right) => left.id.localeCompare(right.id));
        if (!members.length) continue;
        lines.push(`  subgraph ${title}`);
        for (const component of members) {
          const label = `${component.display_name}\n(${component.type})`;
          lines.push(`    ${nodeDeclaration(component, label)}`);
          groupedIds.add(component.id);
        }
        lines.push("  end");
      }

      for (const component of visibleComponents.sort((left, right) => left.id.localeCompare(right.id))) {
        if (groupedIds.has(component.id)) continue;
        const label = `${component.display_name}\n(${component.type})`;
        lines.push(`  ${nodeDeclaration(component, label)}`);
      }

      for (const relationship of visibleRelationshipsList) {
        lines.push(`  ${relationship.source} -->|${relationship.label}| ${relationship.target}`);
      }

      const classMap = new Map();
      for (const component of visibleComponents) {
        componentClasses(component).forEach((className) => {
          if (!classMap.has(className)) classMap.set(className, []);
          classMap.get(className).push(component.id);
        });
      }
      const classDefs = style.mermaid_classes;
      Object.entries(classDefs).forEach(([className, definition]) => {
        if (classMap.has(className)) lines.push(`  classDef ${className} ${definition}`);
      });
      classMap.forEach((ids, className) => {
        if (ids.length) lines.push(`  class ${ids.join(",")} ${className}`);
      });

      return lines.join("\n");
    }

    function currentViewStatePayload() {
      return {
        blueprint_name: blueprintName,
        root_path: blueprintRootPath,
        nodes: Array.from(layoutPositions.entries()).map(([id, position]) => ({
          id,
          x: position.x,
          y: position.y,
        })),
        hidden_components: [],
        metadata: {
          exported_from: "preview",
          zoom: zoomLevel,
        },
      };
    }

    function currentViewPayload() {
      return {
        name: blueprintName,
        root_path: blueprintRootPath,
        components: filteredComponents(),
        relationships: visibleRelationships(),
        evidence: visibleEvidence(),
      };
    }

    function currentViewBundle() {
      return {
        blueprint: currentViewPayload(),
        view_state: currentViewStatePayload(),
      };
    }

    function componentClasses(component) {
      if (component.type === "cloud") return [`cloud-${component.provider || "generic"}`];
      const name = shapeOf(component.type).mermaid_class;
      return name ? [name] : [];
    }

    function nodeDeclaration(component, label) {
      const [opening, closing] = shapeOf(component.type).mermaid;
      return `${component.id}${opening}${label}${closing}`;
    }

    function captureLayoutPositions(positions) {
      layoutPositions = positions;
    }

    function computeLayout(visibleComponents) {
      const ordered = groups.map(([title, types], columnIndex) => {
        const members = visibleComponents
          .filter((component) => types.has(component.type))
          .sort((left, right) => left.id.localeCompare(right.id));
        return { title, columnIndex, members };
      });
      const ungrouped = visibleComponents
        .filter((component) => !ordered.some((group) => group.members.some((item) => item.id === component.id)))
        .sort((left, right) => left.id.localeCompare(right.id));
      if (ungrouped.length) ordered.push({ title: style.fallback_lane, columnIndex: ordered.length, members: ungrouped });

      const positions = new Map();
      const margins = style.layout.margins;
      const columnWidth = style.layout.column_width;
      const rowGap = style.layout.row_gap;

      ordered.forEach((group, index) => {
        const baseX = margins.left + index * columnWidth;
        group.members.forEach((component, rowIndex) => {
          const size = nodeSize(component);
          const seededNode = seededViewNodes.get(component.id);
          const centerX = seededNode && Number.isFinite(seededNode.x) ? seededNode.x : baseX + size.width / 2;
          const centerY = seededNode && Number.isFinite(seededNode.y) ? seededNode.y : margins.top + rowIndex * rowGap + size.height / 2;
          const x = Math.round(centerX - size.width / 2);
          const y = Math.round(centerY - size.height / 2);
          positions.set(component.id, {
            x,
            y,
            width: size.width,
            height: size.height,
            centerX: x + size.width / 2,
            centerY: y + size.height / 2,
            group: group.title,
          });
        });
      });

      const widths = Array.from(positions.values()).map((item) => item.x + item.width);
      const heights = Array.from(positions.values()).map((item) => item.y + item.height);
      return {
        positions,
        width: Math.max(style.layout.min_width, (widths.length ? Math.max(...widths) : 0) + margins.right),
        height: Math.max(style.layout.min_height, (heights.length ? Math.max(...heights) : 0) + margins.bottom),
        groupTitles: ordered.map((group, index) => {
          const x = margins.left + index * columnWidth;
          return { title: group.title, x };
        }),
      };
    }

    function nodeSize(component) {
      const [width, height] = component.icon_uri ? style.icon_node_size : shapeOf(component.type).size;
      return { width, height };
    }

    // Lines run sideways only in port stubs and in free bands between rows, up and down only between columns.
    function routeEdges(boxes, pairs) {
      const settings = style.svg.routing;
      // Boxes whose sideways ranges touch form a column. Between two columns nothing stands.
      const columns = [];
      let edge = -Infinity;
      Array.from(boxes.entries()).sort((a, b) => a[1].x - b[1].x).forEach(([id, box]) => {
        if (box.x > edge) columns.push([]);
        columns[columns.length - 1].push(id);
        edge = Math.max(edge, box.x + box.width);
      });
      const minX = (column) => Math.min(...column.map((id) => boxes.get(id).x));
      const columnOf = new Map(columns.flatMap((column, index) => column.map((id) => [id, index])));
      const left = columns.map(minX);
      const right = columns.map((column) => Math.max(...column.map((id) => boxes.get(id).x + boxes.get(id).width)));

      const bands = [];
      Array.from(boxes.values()).map((box) => [box.y, box.y + box.height]).sort((a, b) => a[0] - b[0]).forEach(([low, high]) => {
        const last = bands[bands.length - 1];
        if (last && low <= last[1]) last[1] = Math.max(last[1], high);
        else bands.push([low, high]);
      });

      const spread = (end, other) => {
        const sides = new Map();
        pairs.forEach((pair) => {
          if (!sides.has(pair[end])) sides.set(pair[end], []);
          sides.get(pair[end]).push(pair);
        });
        const ports = new Map();
        sides.forEach((users, id) => {
          const box = boxes.get(id);
          users.sort((a, b) => boxes.get(a[other]).y - boxes.get(b[other]).y);
          users.forEach((pair, position) => ports.set(pair, Math.round(box.y + box.height * (position + 1) / (users.length + 1))));
        });
        return ports;
      };
      const outPort = spread(0, 1);
      const inPort = spread(1, 0);

      const gutters = new Map();
      const channels = new Map();
      const add = (map, key, value) => (map.has(key) ? map.get(key).push(value) : map.set(key, [value]));
      const plans = pairs.map((pair) => {
        const leave = columnOf.get(pair[0]) + 1;
        const enter = columnOf.get(pair[1]);
        const plan = { pair, leave, enter, channel: null };
        add(gutters, leave, { plan, side: "outX" });
        if (leave !== enter) {
          add(gutters, enter, { plan, side: "inX" });
          const upper = Math.min(boxes.get(pair[0]).y, boxes.get(pair[1]).y);
          plan.channel = bands.findIndex(([low, high]) => low <= upper && upper <= high);
          add(channels, plan.channel, plan);
        }
        return plan;
      });

      gutters.forEach((users, index) => {
        const start = index ? right[index - 1] : 0;
        const end = index < columns.length ? left[index] : start + settings.end_gutter;
        const width = Math.max(end - settings.label_zone - start, settings.min_track_zone);
        users.sort((a, b) => inPort.get(a.plan.pair) - inPort.get(b.plan.pair) || outPort.get(a.plan.pair) - outPort.get(b.plan.pair));
        users.forEach((user, position) => { user.plan[user.side] = start + width * (position + 1) / (users.length + 1); });
      });
      channels.forEach((users, index) => {
        const top = bands[index][1];
        const bottom = index + 1 < bands.length ? bands[index + 1][0] : top + settings.last_channel;
        users.forEach((plan, position) => { plan.lane = top + (bottom - top) * (position + 1) / (users.length + 1); });
      });

      return new Map(plans.map((plan) => {
        const [source, target] = plan.pair.map((id) => boxes.get(id));
        const start = [source.x + source.width, outPort.get(plan.pair)];
        const end = [target.x, inPort.get(plan.pair)];
        const points = plan.channel === null
          ? [start, [plan.outX, start[1]], [plan.outX, end[1]], end]
          : [start, [plan.outX, start[1]], [plan.outX, plan.lane], [plan.inX, plan.lane], [plan.inX, end[1]], end];
        return [JSON.stringify(plan.pair), points];
      }));
    }

    function nodeMarkup(component, position) {
      const hasOfficialIcon = Boolean(component.icon_uri);
      const providerBadge = component.provider
        && !hasOfficialIcon
        ? `<g class="provider-badge"><rect x="${position.x + position.width - 52}" y="${position.y + 10}" width="40" height="18" rx="9" fill="${colour.surface}" fill-opacity="0.86" stroke="${colour.badge_stroke}"></rect><text x="${position.x + position.width - 32}" y="${position.y + 23}" text-anchor="middle" font-size="10" font-weight="700" fill="${colour.provider_badge}">${escapeHtml(component.provider.toUpperCase())}</text></g>`
        : "";
      const title = `<title>${escapeHtml(component.id)}</title>`;
      const subtitleY = hasOfficialIcon ? position.y + position.height - 10 : position.y + position.height - 16;
      const subtitle = `<text x="${position.centerX}" y="${subtitleY}" text-anchor="middle" font-size="${hasOfficialIcon ? 10 : 11}" fill="${colour.muted}">${escapeHtml(component.type)}</text>`;
      const iconMarkup = hasOfficialIcon
        ? `<circle cx="${position.centerX}" cy="${position.y + 38}" r="34" fill="${colour.surface}" fill-opacity="0.94" stroke="${colour.icon_stroke}" stroke-width="1.5"></circle><image href="${component.icon_uri}" x="${position.centerX - 30}" y="${position.y + 8}" width="60" height="60" preserveAspectRatio="xMidYMid meet"></image>`
        : "";
      const labelY = hasOfficialIcon ? position.y + 84 : position.y + 34;
      const label = `<text x="${position.centerX}" y="${labelY}" text-anchor="middle" font-size="${hasOfficialIcon ? 13 : 14}" font-weight="700" fill="${colour.node_label}">${escapeHtml(component.display_name)}</text>`;
      if (hasOfficialIcon) {
        return `<g class="node node-icon" data-component-id="${escapeHtml(component.id)}">${title}<rect x="${position.x}" y="${position.y}" width="${position.width}" height="${position.height}" rx="${style.svg.hit.radius}" fill="${colour.surface}" stroke="${shapeOf(component.type).stroke || style.shapes.default.stroke}" stroke-width="${style.svg.node_stroke}"></rect>${iconMarkup}${label}${subtitle}</g>`;
      }
      if (component.type === "cloud") {
        const d = `M ${position.x + 30} ${position.y + 62} C ${position.x + 18} ${position.y + 62}, ${position.x + 12} ${position.y + 50}, ${position.x + 22} ${position.y + 42} C ${position.x + 22} ${position.y + 26}, ${position.x + 38} ${position.y + 18}, ${position.x + 54} ${position.y + 22} C ${position.x + 62} ${position.y + 10}, ${position.x + 90} ${position.y + 8}, ${position.x + 108} ${position.y + 24} C ${position.x + 126} ${position.y + 18}, ${position.x + 148} ${position.y + 28}, ${position.x + 150} ${position.y + 46} C ${position.x + 162} ${position.y + 50}, ${position.x + 168} ${position.y + 62}, ${position.x + 156} ${position.y + 70} L ${position.x + 32} ${position.y + 70} C ${position.x + 24} ${position.y + 70}, ${position.x + 20} ${position.y + 66}, ${position.x + 30} ${position.y + 62} Z`;
        return `<g class="node node-cloud" data-component-id="${escapeHtml(component.id)}">${title}<path d="${d}" fill="var(--node-fill)" stroke="var(--node-stroke)" stroke-width="2"></path>${providerBadge}${label}${subtitle}</g>`;
      }
      if (component.type === "gateway") {
        const points = `${position.x + 26},${position.y} ${position.x + position.width - 26},${position.y} ${position.x + position.width},${position.y + position.height / 2} ${position.x + position.width - 26},${position.y + position.height} ${position.x + 26},${position.y + position.height} ${position.x},${position.y + position.height / 2}`;
        return `<g class="node node-gateway" data-component-id="${escapeHtml(component.id)}">${title}<polygon points="${points}" fill="var(--node-fill)" stroke="var(--node-stroke)" stroke-width="2"></polygon>${providerBadge}${label}${subtitle}</g>`;
      }
      if (component.type === "storage") {
        const points = `${position.x + 18},${position.y + 18} ${position.x + position.width - 18},${position.y + 18} ${position.x + position.width - 34},${position.y + position.height - 14} ${position.x + 34},${position.y + position.height - 14}`;
        return `<g class="node node-storage" data-component-id="${escapeHtml(component.id)}">${title}<path d="M ${position.x + 14} ${position.y + 20} L ${position.x + 58} ${position.y + 20} L ${position.x + 70} ${position.y + 10} L ${position.x + position.width - 14} ${position.y + 10} L ${position.x + position.width - 24} ${position.y + position.height - 12} L ${position.x + 24} ${position.y + position.height - 12} Z" fill="var(--node-fill)" stroke="var(--node-stroke)" stroke-width="2"></path>${providerBadge}${label}${subtitle}</g>`;
      }
      if (component.type === "datastore") {
        return `<g class="node node-datastore" data-component-id="${escapeHtml(component.id)}">${title}<ellipse cx="${position.centerX}" cy="${position.y + 18}" rx="${(position.width - 28) / 2}" ry="12" fill="var(--node-fill)" stroke="var(--node-stroke)" stroke-width="2"></ellipse><rect x="${position.x + 14}" y="${position.y + 18}" width="${position.width - 28}" height="${position.height - 34}" fill="var(--node-fill)" stroke="var(--node-stroke)" stroke-width="2"></rect><ellipse cx="${position.centerX}" cy="${position.y + position.height - 16}" rx="${(position.width - 28) / 2}" ry="12" fill="var(--node-fill)" stroke="var(--node-stroke)" stroke-width="2"></ellipse>${providerBadge}${label}${subtitle}</g>`;
      }
      return `<g class="node node-standard" data-component-id="${escapeHtml(component.id)}">${title}<rect x="${position.x}" y="${position.y}" width="${position.width}" height="${position.height}" rx="20" fill="var(--node-fill)" stroke="var(--node-stroke)" stroke-width="2"></rect>${providerBadge}${label}${subtitle}</g>`;
    }

    function downloadFile(filename, content, mimeType) {
      const blob = new Blob([content], { type: mimeType });
      const url = URL.createObjectURL(blob);
      const link = document.createElement("a");
      link.href = url;
      link.download = filename;
      document.body.appendChild(link);
      link.click();
      link.remove();
      URL.revokeObjectURL(url);
    }

    function pointerToSvg(event) {
      if (!currentSvg) return { x: 0, y: 0 };
      const rect = currentSvg.getBoundingClientRect();
      const viewBox = currentSvg.viewBox.baseVal;
      const x = ((event.clientX - rect.left) / rect.width) * viewBox.width;
      const y = ((event.clientY - rect.top) / rect.height) * viewBox.height;
      return { x, y };
    }

    function scheduleRender() {
      if (pendingRender) return;
      pendingRender = window.requestAnimationFrame(() => {
        pendingRender = 0;
        renderDiagram();
      });
    }

    function updateSeedPosition(componentId, x, y) {
      const existing = seededViewNodes.get(componentId) || { id: componentId };
      seededViewNodes.set(componentId, {
        ...existing,
        id: componentId,
        x: Math.round(x),
        y: Math.round(y),
      });
    }

    function bindDrag(node, componentId) {
      node.addEventListener("pointerdown", (event) => {
        if (event.button !== 0) return;
        const position = layoutPositions.get(componentId);
        if (!position) return;
        selectedRelationshipKey = null;
        selectedComponentId = componentId;
        const pointer = pointerToSvg(event);
        dragState = {
          componentId,
          offsetX: pointer.x - position.x,
          offsetY: pointer.y - position.y,
          moved: false,
        };
        node.classList.add("is-dragging");
        syncUrl();
        applySelection();
        event.preventDefault();
      });
    }

    function handleDragMove(event) {
      if (!dragState) return;
      const pointer = pointerToSvg(event);
      const nextX = Math.max(style.preview.drag_min.x, pointer.x - dragState.offsetX);
      const nextY = Math.max(style.preview.drag_min.y, pointer.y - dragState.offsetY);
      dragState.moved = true;
      updateSeedPosition(dragState.componentId, nextX, nextY);
      layoutPositions.set(dragState.componentId, { x: Math.round(nextX), y: Math.round(nextY) });
      syncCoordinateHud();
      scheduleRender();
    }

    function handleDragEnd() {
      if (!dragState) return;
      suppressNodeClick = dragState.moved;
      dragState = null;
      syncUrl();
      scheduleRender();
      setStatus("Layout updated");
    }

    function buildExportHtml() {
      const mermaidSource = buildGraphDefinition();
      const escapedMermaid = mermaidSource
        .replace(/&/g, "&amp;")
        .replace(/</g, "&lt;")
        .replace(/>/g, "&gt;");
      return [
        "<!DOCTYPE html>",
        "<html lang=\"en\">",
        "<head>",
        "  <meta charset=\"utf-8\">",
        "  <meta name=\"viewport\" content=\"width=device-width, initial-scale=1\">",
        "  <title>Stackscope Export: " + escapeHtml(blueprintName) + "</title>",
        "  <style>",
        "    body { margin: 0; font-family: ui-sans-serif, -apple-system, BlinkMacSystemFont, \"Segoe UI\", sans-serif; background: " + colour.page_background + "; color: " + colour.node_label + "; }",
        "    main { max-width: 1400px; margin: 0 auto; padding: 24px; }",
        "    h1 { margin: 0 0 8px; font-size: 2.4rem; letter-spacing: -0.04em; }",
        "    p { margin: 0 0 16px; color: " + colour.muted + "; }",
        "    .frame { border: 1px solid " + colour.frame_border + "; border-radius: 18px; padding: 16px; background: white; overflow: auto; }",
        "  </style>",
        "</head>",
        "<body>",
        "  <main>",
        "    <h1>" + escapeHtml(blueprintName) + "</h1>",
        "    <p>Exported current Stackscope view from " + escapeHtml(blueprintRootPath) + "</p>",
        "    <div class=\"frame\">",
        "      <div class=\"mermaid\">" + escapedMermaid + "</div>",
        "    </div>",
        "  </main>",
        "  <script src=\"https://cdn.jsdelivr.net/npm/mermaid@12.4.1/dist/mermaid.min.js\"><\/script>",
        "  <script>",
        "    mermaid.initialize({ startOnLoad: true, theme: \"base\", flowchart: { useMaxWidth: false, htmlLabels: true } });",
        "  <\/script>",
        "</body>",
        "</html>"
      ].join("\n");
    }

    function applySelection() {
      const map = nodeMap();
      const allNodes = Array.from(map.values());
      const allEdges = currentSvg ? Array.from(currentSvg.querySelectorAll("g.edgePath")) : [];
      const allEdgeLabels = currentSvg ? Array.from(currentSvg.querySelectorAll("g.edgeLabel")) : [];
      const visibleIds = filteredComponentIds();
      const visibleRelationshipKeys = new Set(visibleRelationships().map((relationship) => relationship.key));
      if (selectedComponentId && !visibleIds.has(selectedComponentId)) selectedComponentId = null;
      if (selectedRelationshipKey && !visibleRelationshipKeys.has(selectedRelationshipKey)) selectedRelationshipKey = null;

      allNodes.forEach((node) => node.classList.remove("is-selected", "is-dimmed"));
      allEdges.forEach((edge) => edge.classList.remove("is-selected", "is-dimmed"));
      allEdgeLabels.forEach((edge) => edge.classList.remove("is-selected", "is-dimmed"));
      componentButtons.forEach((button) => button.classList.toggle("is-active", button.dataset.componentId === selectedComponentId));
      typeButtons.forEach((button) => button.classList.toggle("is-active", button.dataset.componentType === activeTypeFilter));
      sourceButtons.forEach((button) => button.classList.toggle("is-active", button.dataset.sourceTag === activeSourceFilter));
      relationshipButtons.forEach((button) => button.classList.toggle("is-active", button.dataset.relationshipKey === selectedRelationshipKey));

      const selectedRelationship = relationships.find((item) => item.key === selectedRelationshipKey) || null;
      if (selectedRelationship) {
        const edgeIndex = relationships.findIndex((item) => item.key === selectedRelationship.key);
        const sourceNode = map.get(selectedRelationship.source);
        const targetNode = map.get(selectedRelationship.target);
        if (sourceNode) sourceNode.classList.add("is-selected");
        if (targetNode) targetNode.classList.add("is-selected");
        allNodes.forEach((node) => {
          if (node !== sourceNode && node !== targetNode) node.classList.add("is-dimmed");
        });
        if (allEdges[edgeIndex]) allEdges[edgeIndex].classList.add("is-selected");
        if (allEdgeLabels[edgeIndex]) allEdgeLabels[edgeIndex].classList.add("is-selected");
        allEdges.forEach((edge, index) => {
          if (index !== edgeIndex) edge.classList.add("is-dimmed");
        });
        allEdgeLabels.forEach((label, index) => {
          if (index !== edgeIndex) label.classList.add("is-dimmed");
        });
        renderInspector(null, selectedRelationship);
        syncCoordinateHud();
        return;
      }

      if (!selectedComponentId || !map.has(selectedComponentId)) {
        renderInspector(components.find((component) => component.id === selectedComponentId) || null, null);
        syncCoordinateHud();
        return;
      }

      const selectedNode = map.get(selectedComponentId);
      const { edges, labels } = edgeElementsFor(selectedComponentId);
      allNodes.forEach((node) => {
        if (node !== selectedNode) node.classList.add("is-dimmed");
      });
      allEdges.forEach((edge) => {
        if (!edges.includes(edge)) edge.classList.add("is-dimmed");
      });
      allEdgeLabels.forEach((label) => {
        if (!labels.includes(label)) label.classList.add("is-dimmed");
      });
      selectedNode.classList.add("is-selected");
      edges.forEach((edge) => edge.classList.add("is-selected"));
      labels.forEach((label) => label.classList.add("is-selected"));
      renderInspector(components.find((component) => component.id === selectedComponentId) || null, null);
      syncCoordinateHud();
    }

    function applyFilters() {
      const visibleIds = filteredComponentIds();
      componentButtons.forEach((button) => {
        button.parentElement.hidden = !visibleIds.has(button.dataset.componentId);
      });
      relationshipButtons.forEach((button) => {
        const relationship = relationships.find((item) => item.key === button.dataset.relationshipKey);
        button.parentElement.hidden = !(relationship && visibleIds.has(relationship.source) && visibleIds.has(relationship.target));
      });
      syncUrl();
      renderDiagram();
    }

    function renderDiagram() {
      const visibleComponents = filteredComponents();
      const visibleRelationshipsList = visibleRelationships();
      const layoutData = computeLayout(visibleComponents);
      captureLayoutPositions(new Map(Array.from(layoutData.positions.entries()).map(([componentId, position]) => [componentId, {
        x: Math.round(position.centerX),
        y: Math.round(position.centerY),
      }])));

      const svgParts = [
        `<svg width="${layoutData.width}" height="${layoutData.height}" viewBox="0 0 ${layoutData.width} ${layoutData.height}" xmlns="http://www.w3.org/2000/svg" role="img" aria-label="architecture-diagram">`,
        `<defs><marker id="arrowhead" markerWidth="10" markerHeight="10" refX="8" refY="5" orient="auto"><path d="M 0 0 L 10 5 L 0 10 z" fill="${colour.edge}"></path></marker></defs>`,
        `<style>
          .group-title { font-size: 12px; letter-spacing: 0.14em; text-transform: uppercase; fill: ${colour.muted}; font-weight: 700; }
          .group-band { fill: ${colour.band_fill}; stroke: ${colour.band_stroke}; stroke-dasharray: 6 8; }
          .node { cursor: pointer; --node-fill: ${style.shapes.default.fill}; --node-stroke: ${style.shapes.default.stroke}; }
          .node-standard { --node-fill: ${style.shapes.default.fill}; --node-stroke: ${style.shapes.default.stroke}; }
          .node-gateway { --node-fill: ${style.shapes.gateway.fill}; --node-stroke: ${style.shapes.gateway.stroke}; }
          .node-storage { --node-fill: ${style.shapes.storage.fill}; --node-stroke: ${style.shapes.storage.stroke}; }
          .node-datastore { --node-fill: ${style.shapes.datastore.fill}; --node-stroke: ${style.shapes.datastore.stroke}; }
${Object.entries(style.cloud_colours).filter(([name]) => name !== "generic").map(([name, pair]) => `          .node-cloud[data-provider="${name}"] { --node-fill: ${pair[0]}; --node-stroke: ${pair[1]}; }\n`).join("")}          .node-cloud { --node-fill: ${style.cloud_colours.generic[0]}; --node-stroke: ${style.cloud_colours.generic[1]}; }
          .edgePath path { fill: none; stroke-linejoin: round; stroke: ${colour.edge}; stroke-width: 1.8; marker-end: url(#arrowhead); }
          .edgeLabel text { font-size: 11px; fill: ${colour.edge_label}; }
        </style>`
      ];

      layoutData.groupTitles.forEach((group) => {
        svgParts.push(`<text class="group-title" x="${group.x}" y="28">${escapeHtml(group.title)}</text>`);
        svgParts.push(`<rect class="group-band" x="${group.x - 16}" y="40" width="224" height="${layoutData.height - 88}" rx="24"></rect>`);
      });

      // Relationships between the same two boxes share one line and are named one above the other.
      const drawn = visibleRelationshipsList.filter((item) => layoutData.positions.has(item.source) && layoutData.positions.has(item.target));
      const pairs = Array.from(new Set(drawn.map((item) => JSON.stringify([item.source, item.target])))).map((key) => JSON.parse(key));
      const routes = routeEdges(layoutData.positions, pairs);
      const named = new Map();
      drawn.forEach((relationship) => {
        const key = JSON.stringify([relationship.source, relationship.target]);
        const points = routes.get(key);
        const above = named.get(key) || 0;
        named.set(key, above + 1);
        const [endX, endY] = points[points.length - 1];
        const attributes = `data-relationship-key="${escapeHtml(relationship.key)}" data-source="${escapeHtml(relationship.source)}" data-target="${escapeHtml(relationship.target)}"`;
        const d = "M " + points.map(([x, y]) => `${Math.round(x)} ${Math.round(y)}`).join(" L ");
        svgParts.push(`<g class="edgePath" ${attributes}><title>${escapeHtml(relationship.key)}</title><path d="${d}"></path></g>`);
        svgParts.push(`<g class="edgeLabel" ${attributes}><text x="${endX - style.svg.label_inset}" y="${endY - style.svg.label_rise - above * style.svg.label_line}" text-anchor="end">${escapeHtml(relationship.label)}</text></g>`);
      });

      visibleComponents.forEach((component) => {
        const position = layoutData.positions.get(component.id);
        if (!position) return;
        const markup = nodeMarkup(component, position).replace("node-cloud", `node-cloud" data-provider="${escapeHtml(component.provider || "")}`);
        svgParts.push(markup);
      });
      svgParts.push("</svg>");

      root.innerHTML = svgParts.join("");
      currentSvg = root.querySelector("svg");
      syncZoom();
      const map = nodeMap();
      map.forEach((node, componentId) => {
        bindDrag(node, componentId);
        node.addEventListener("click", () => {
          if (suppressNodeClick) {
            suppressNodeClick = false;
            return;
          }
          selectedRelationshipKey = null;
          selectedComponentId = componentId === selectedComponentId ? null : componentId;
          syncUrl();
          applySelection();
        });
      });
      currentSvg.querySelectorAll("g.edgePath, g.edgeLabel").forEach((edgeElement) => {
        edgeElement.addEventListener("click", () => {
          selectedComponentId = null;
          const relationshipKey = edgeElement.dataset.relationshipKey || null;
          selectedRelationshipKey = relationshipKey === selectedRelationshipKey ? null : relationshipKey;
          syncUrl();
          applySelection();
        });
      });
      applySelection();
    }
    if (document.readyState === "loading") {
      document.addEventListener("DOMContentLoaded", renderDiagram, { once: true });
    } else {
      renderDiagram();
    }
    componentButtons.forEach((button) => {
      button.addEventListener("click", () => {
        selectedRelationshipKey = null;
        selectedComponentId = button.dataset.componentId === selectedComponentId ? null : button.dataset.componentId;
        syncUrl();
        applySelection();
      });
    });
    relationshipButtons.forEach((button) => {
      button.addEventListener("click", () => {
        selectedComponentId = null;
        selectedRelationshipKey = button.dataset.relationshipKey === selectedRelationshipKey ? null : button.dataset.relationshipKey;
        syncUrl();
        applySelection();
      });
    });
    typeButtons.forEach((button) => {
      button.addEventListener("click", () => {
        activeTypeFilter = button.dataset.componentType === activeTypeFilter ? null : button.dataset.componentType;
        applyFilters();
      });
    });
    sourceButtons.forEach((button) => {
      button.addEventListener("click", () => {
        activeSourceFilter = button.dataset.sourceTag === activeSourceFilter ? null : button.dataset.sourceTag;
        applyFilters();
      });
    });
    copyLinkButton.addEventListener("click", async () => {
      syncUrl();
      try {
        await navigator.clipboard.writeText(window.location.href);
        setStatus("Link copied");
      } catch (error) {
        setStatus("Copy failed");
      }
    });
    resetViewButton.addEventListener("click", () => {
      selectedComponentId = null;
      selectedRelationshipKey = null;
      activeTypeFilter = null;
      activeSourceFilter = null;
      isSidebarCollapsed = false;
      seededViewNodes = cloneSeedMap(initialNodeSeeds);
      searchInput.value = "";
      hideLibrariesToggle.checked = false;
      hideDeliveryToggle.checked = false;
      syncSidebarState();
      applyFilters();
      setStatus("View reset");
    });
    exportMermaidButton.addEventListener("click", () => {
      downloadFile("stackscope-view.mmd", buildGraphDefinition(), "text/plain;charset=utf-8");
      setStatus("Mermaid exported");
    });
    exportHtmlButton.addEventListener("click", () => {
      downloadFile("stackscope-view.html", buildExportHtml(), "text/html;charset=utf-8");
      setStatus("HTML exported");
    });
    exportViewButton.addEventListener("click", () => {
      downloadFile("view.json", JSON.stringify(currentViewStatePayload(), null, 2), "application/json;charset=utf-8");
      setStatus("View exported");
    });
    exportJsonButton.addEventListener("click", () => {
      downloadFile("stackscope-view.json", JSON.stringify(currentViewBundle(), null, 2), "application/json;charset=utf-8");
      setStatus("JSON exported");
    });
    zoomOutButton.addEventListener("click", () => {
      zoomLevel -= style.preview.zoom.step;
      syncZoom();
      syncUrl();
    });
    zoomInButton.addEventListener("click", () => {
      zoomLevel += style.preview.zoom.step;
      syncZoom();
      syncUrl();
    });
    zoomResetButton.addEventListener("click", () => {
      zoomLevel = 1;
      syncZoom();
      syncUrl();
    });
    sidebarToggle.addEventListener("click", () => {
      isSidebarCollapsed = !isSidebarCollapsed;
      syncSidebarState();
      syncUrl();
    });
    searchInput.addEventListener("input", applyFilters);
    hideLibrariesToggle.addEventListener("change", applyFilters);
    hideDeliveryToggle.addEventListener("change", applyFilters);
    window.addEventListener("pointermove", handleDragMove);
    window.addEventListener("pointerup", handleDragEnd);
    window.addEventListener("pointercancel", handleDragEnd);
    searchInput.value = params.get("search") || "";
    syncZoom();
    syncSidebarState();
    applyFilters();
  
