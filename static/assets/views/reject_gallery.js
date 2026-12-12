(function () {
  window.RejectGalleryView = {
    props: ["refreshTick"],
    data: function () {
      return { rows: [], archive: [] };
    },
    watch: {
      refreshTick: function () {
        this.load();
      },
    },
    mounted: function () {
      this.load();
    },
    methods: {
      load: async function () {
        const rej = await window.MllpApi.rejects();
        if (rej.status === 200) {
          this.rows = (rej.data.rows || []).map(function (row) {
            return Object.assign({}, row, { audit: parseAudit(row.audit_json) });
          });
        }
        const arc = await window.MllpApi.archive();
        if (arc.status === 200) {
          this.archive = arc.data.rows || [];
        }
      },
      isCoreNack: function (row) {
        return row.kind === "core_nack";
      },
    },
    template: `
    <section class="panel reject-gallery">
      <header>
        <h2>拒收廊与归档旁路</h2>
        <p class="muted">在途与归档分栏展示，避免 archive_mix 混读。</p>
      </header>
      <div class="split">
        <div>
          <h3>拒收廊</h3>
          <ul class="timeline">
            <li v-for="row in rows" :key="row.id" :class="{'danger-line': isCoreNack(row)}">
              <strong>{{ row.control_id || '（无控制号）' }}</strong>
              <span class="pill" :class="isCoreNack(row) ? 'stub' : ''">{{ row.reason }}</span>
              <span v-if="row.detail"> · {{ row.detail }}</span>
              <div v-if="isCoreNack(row) && row.audit" class="nack-audit">
                <small>核心应答码：{{ row.audit.ack_code }}（{{ row.audit.ack_status_text || '无附言' }}）</small>
                <small>处置：{{ row.audit.policy === 'hard_reject' ? '当场硬拒 · 落地册零增' : row.audit.policy }}</small>
                <small>原始应答：{{ row.audit.raw_ack_text }}</small>
              </div>
              <small>{{ row.created_at }}</small>
            </li>
          </ul>
        </div>
        <div>
          <h3>只读归档</h3>
          <ul class="timeline muted-archive">
            <li v-for="row in archive" :key="row.id">
              {{ row.control_id }} · {{ row.message_type }}
              <small>{{ row.archived_at }}</small>
            </li>
          </ul>
        </div>
      </div>
    </section>
    `,
  };

  function parseAudit(raw) {
    if (!raw) {
      return null;
    }
    try {
      const obj = JSON.parse(raw);
      return obj && JSON.stringify(obj) !== "{}" ? obj : null;
    } catch (e) {
      return null;
    }
  }
})();
