class LearningGraphView {
  constructor(stage, canvas, detail) {
    this.stage = stage;
    this.canvas = canvas;
    this.detail = detail;
    this.nodes = new Map();
    this.edges = [];
  }

  render(graph, relations) {
    this.stage.querySelectorAll('.kg-node').forEach(node => node.remove());
    this.detail.replaceChildren();
    this.nodes.clear();
    this.edges = graph.edges;
    this.selected = null;
    this.relations = relations;

    const kinds = {
      EvidencePattern: ['evidence', 'Bằng chứng'],
      DiagnosticRule: ['rules', 'Luật'],
      ProgrammingBug: ['bugs', 'Lỗi'],
      Symptom: ['bugs', 'Triệu chứng'],
      Misconception: ['bugs', 'Hiểu nhầm'],
      ProgrammingConcept: ['concepts', 'Khái niệm'],
      KnowledgePoint: ['concepts', 'Kiến thức'],
      RepairPlan: ['repairs', 'Hướng sửa'],
      RemediationPlan: ['repairs', 'Kế hoạch ôn tập'],
      RepairAction: ['repairs', 'Bước sửa'],
      Problem: ['practice', 'Bài tập'],
    };
    const columns = new Map(
      ['evidence', 'rules', 'bugs', 'concepts', 'repairs', 'practice', 'other']
        .map(group => [group, []]),
    );
    for (const node of graph.nodes) {
      const [group, title] = kinds[node.kind] ?? ['other', node.kind];
      columns.get(group).push({node, group, title});
    }

    const nodeWidth = 148;
    const nodeHeight = 48;
    const columnWidth = 193;
    const rowHeight = 68;
    const margin = 24;
    const groups = [...columns.values()].filter(group => group.length);
    const rows = Math.max(1, ...groups.map(group => group.length));
    this.width = Math.max(240, groups.length * columnWidth - (columnWidth - nodeWidth) + 2 * margin);
    this.height = rows * rowHeight - (rowHeight - nodeHeight) + 2 * margin;
    this.stage.style.width = this.width + 'px';
    this.stage.style.height = this.height + 'px';
    for (const [column, group] of groups.entries()) {
      for (const [row, {node, group: kind, title}] of group.entries()) {
        const x = margin + column * columnWidth;
        const y = margin + row * rowHeight + (rows - group.length) * rowHeight / 2;
        const button = document.createElement('button');
        button.type = 'button';
        button.className = 'kg-node';
        button.dataset.group = kind;
        button.title = node.source_id;
        button.setAttribute('aria-pressed', 'false');
        Object.assign(button.style, {
          left: x + 'px', top: y + 'px', width: nodeWidth + 'px', height: nodeHeight + 'px',
        });
        const type = document.createElement('small');
        const name = document.createElement('strong');
        type.textContent = title;
        name.textContent = node.name;
        button.append(type, name);
        button.addEventListener('click', () => this.select(node.id));
        this.stage.append(button);
        this.nodes.set(node.id, {
          node, button, x: x + nodeWidth / 2, y: y + nodeHeight / 2,
          halfWidth: nodeWidth / 2, halfHeight: nodeHeight / 2,
        });
      }
    }
    const scale = Math.min(window.devicePixelRatio || 1, 2);
    this.canvas.width = this.width * scale;
    this.canvas.height = this.height * scale;
    this.canvas.style.width = this.width + 'px';
    this.canvas.style.height = this.height + 'px';
    this.canvas.getContext('2d')?.setTransform(scale, 0, 0, scale, 0, 0);
    if (graph.nodes.length) {
      this.detail.textContent = 'Chọn một nút để xem ID nguồn và các quan hệ của nó.';
    }
    this.draw();
  }

  select(id) {
    const active = this.nodes.get(id);
    const previous = this.nodes.get(this.selected);
    previous?.button.setAttribute('aria-pressed', 'false');
    this.selected = id;
    active.button.setAttribute('aria-pressed', 'true');

    const heading = document.createElement('strong');
    heading.textContent = active.node.name;
    const source = document.createElement('code');
    source.textContent = active.node.source_id;
    this.detail.replaceChildren(heading, ' · ', source);
    const list = document.createElement('ul');
    for (const relation of this.edges) {
      if (relation.source !== id && relation.target !== id) continue;
      const from = this.nodes.get(relation.source).node.name;
      const to = this.nodes.get(relation.target).node.name;
      const item = document.createElement('li');
      item.textContent = from + ' → ' + (this.relations[relation.relation] ?? relation.relation) + ' → ' + to;
      list.append(item);
    }
    if (list.childElementCount) this.detail.append(list);
    this.draw();
  }

  draw() {
    const ctx = this.canvas.getContext('2d');
    if (!ctx) return;
    ctx.clearRect(0, 0, this.width, this.height);
    for (const edge of this.edges) {
      const from = this.nodes.get(edge.source);
      const to = this.nodes.get(edge.target);
      if (!from || !to || from === to) continue;
      const dx = to.x - from.x;
      const dy = to.y - from.y;
      const sameColumn = dx === 0;
      const bend = sameColumn ? 25 : 0;
      const out = 1 / Math.max(Math.abs(dx) / from.halfWidth, Math.abs(dy) / from.halfHeight);
      const into = 1 / Math.max(Math.abs(dx) / to.halfWidth, Math.abs(dy) / to.halfHeight);
      const x0 = sameColumn ? from.x + from.halfWidth : from.x + dx * out;
      const y0 = sameColumn ? from.y : from.y + dy * out;
      const x1 = sameColumn ? to.x + to.halfWidth + 2 : to.x - dx * into;
      const y1 = sameColumn ? to.y : to.y - dy * into;
      const middleX = (x0 + x1) / 2 + bend;
      const middleY = (y0 + y1) / 2;
      const angle = Math.atan2(y1 - middleY, x1 - middleX);
      const selected = edge.source === this.selected || edge.target === this.selected;
      const color = selected ? '#93c5fd' : this.selected ? '#44546c' : '#8193ab';
      ctx.strokeStyle = color;
      ctx.fillStyle = color;
      ctx.lineWidth = selected ? 2.2 : 1.2;
      ctx.beginPath();
      ctx.moveTo(x0, y0);
      ctx.quadraticCurveTo(middleX, middleY, x1, y1);
      ctx.stroke();
      ctx.beginPath();
      ctx.moveTo(x1, y1);
      for (const side of [-1, 1]) {
        ctx.lineTo(x1 - 8 * Math.cos(angle + side * 0.48), y1 - 8 * Math.sin(angle + side * 0.48));
      }
      ctx.closePath();
      ctx.fill();
    }
  }
}
