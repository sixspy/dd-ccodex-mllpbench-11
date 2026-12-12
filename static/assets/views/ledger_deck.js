(function () {
  window.LedgerDeckView = {
    props: ["refreshTick"],
    data: function () {
      return { rows: [], filter: "", loading: false };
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
        this.loading = true;
        const res = await window.MllpApi.messages();
        this.loading = false;
        if (res.status === 200) {
          this.rows = res.data.rows || [];
        }
      },
      filteredRows: function () {
        const q = this.filter.trim().toLowerCase();
        if (!q) {
          return this.rows;
        }
        return this.rows.filter(function (row) {
          return (
            String(row.control_id).toLowerCase().includes(q) ||
            String(row.message_type).toLowerCase().includes(q)
          );
        });
      },
      lampText: function (row) {
        if (row.lamp === "green") {
          return "可签收";
        }
        if (row.lamp === "red") {
          return "核心拒签";
        }
        return "未签收";
      },
      lampTitle: function (row) {
        if (row.lamp === "red") {
          return "HIS 核心已回传否定应答（" + (row.signoff_code || "NACK") + "），不得签收";
        }
        if (row.lamp === "green") {
          return "HIS 核心明确肯定应答（" + (row.signoff_code || "AA") + "）";
        }
        return "尚未收到 HIS 核心肯定应答";
      },
    },
    template: `
    <section class="panel ledger-deck">
      <header>
        <h2>落地册甲板</h2>
        <input v-model="filter" placeholder="按控制号或消息类型筛选" />
      </header>
      <table>
        <thead>
          <tr><th>ID</th><th>控制号</th><th>类型</th><th>状态</th><th>签收灯</th><th>路由</th><th>字节</th></tr>
        </thead>
        <tbody>
          <tr v-for="row in filteredRows()" :key="row.id">
            <td>{{ row.id }}</td>
            <td>{{ row.control_id }}</td>
            <td>{{ row.message_type }}</td>
            <td><span class="pill">{{ row.status_label || row.status }}</span></td>
            <td>
              <span
                class="sign-lamp"
                :class="'lamp-' + row.lamp"
                :title="lampTitle(row)"
                :data-control-id="row.control_id"
                :data-lamp="row.lamp"
              >{{ lampText(row) }}</span>
            </td>
            <td>{{ row.route_profile }}</td>
            <td>{{ row.byte_size }}</td>
          </tr>
        </tbody>
      </table>
      <p v-if="loading" class="muted">加载中…</p>
    </section>
    `,
  };
})();
