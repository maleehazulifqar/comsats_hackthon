(function () {
  "use strict";
  const body = document.body;
  const page = body.dataset.page;
  const examId = body.dataset.examId;
  const $ = (sel) => document.querySelector(sel);
  const root = () => document.getElementById("page-body");
  const go = (u) => (window.glassGo ? window.glassGo(u) : (location.href = u));
  const sleep = (ms) => new Promise((r) => setTimeout(r, ms));

  function esc(v) {
    return String(v === null || v === undefined ? "" : v).replace(/[&<>"']/g, (c) =>
      ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c]));
  }
  function flash(text, ok = true) {
    const m = document.getElementById("msg");
    m.textContent = text || "";
    m.className = "msg " + (ok ? "ok" : "err");
    m.style.display = text ? "block" : "none";
  }
  function setBody(html) { root().innerHTML = html; }
  function loading(text = "Loading...") { setBody(`<p class="loading">${esc(text)}</p>`); }
  const fmtDay = (v) => (v ? new Date(v).toLocaleDateString() : "-");
  const fmtTime = (v) => (v ? new Date(v).toLocaleTimeString([], { hour: "2-digit", minute: "2-digit" }) : "-");
  const fmtDate = (v) => (v ? new Date(v).toLocaleString() : "-");
  const localInput = (v) => (v ? v.slice(0, 16) : "");

  // Central API helper: loading, retry (GET par), friendly errors, login redirect
  async function api(url, opts = {}) {
    const method = (opts.method || "GET").toUpperCase();
    const cfg = { method, credentials: "same-origin", headers: {} };
    if (opts.body !== undefined) {
      cfg.headers["Content-Type"] = "application/json";
      cfg.body = JSON.stringify(opts.body);
    }
    const retries = method === "GET" ? 2 : 0;
    for (let attempt = 0; ; attempt++) {
      let res;
      try {
        res = await fetch(url, cfg);
      } catch (netErr) {
        if (attempt < retries) {
          flash("Network slow hai, dobara koshish ho rahi hai...", false);
          await sleep(600 * (attempt + 1));
          continue;
        }
        throw new Error("Network masla hai. Internet check karke dobara koshish karein.");
      }
      let data = {};
      try { data = await res.json(); } catch (_) { data = {}; }
      if (res.status >= 500 && attempt < retries) {
        flash("Server busy hai, dobara koshish ho rahi hai...", false);
        await sleep(600 * (attempt + 1));
        continue;
      }
      if (res.status === 401 && !url.startsWith("/api/auth/")) {
        location.href = "/login";
        throw new Error("Session khatam ho gaya. Dobara login karein.");
      }
      if (!res.ok) throw new Error(data.error || "Kuch ghalat hua. Dobara koshish karein.");
      return data;
    }
  }

  // ---------------- Public ----------------
  function renderLogin() {
    setBody(`<section class="hero">
      <div class="hero-copy">
        <p class="eyebrow">SMART REGISTRATION &amp; FEE PORTAL</p>
        <h1>Calm the<br>chaos.</h1>
        <p class="lead">Fair seats, verified challans and live results &mdash; built to stay up when 8,000 students log in at once.</p>
        <a class="btn" href="#login-form" id="hero-cta">Sign in</a><a class="link-arrow" href="/verify">Verify a challan &rarr;</a>
      </div>
      <section class="card narrow"><h2>Login</h2>
      <form id="login-form">
        <label>Roll number ya email<input id="identifier" required autocomplete="username"></label>
        <label>Password<input id="password" type="password" required autocomplete="current-password"></label>
        <button class="btn" type="submit">Login</button>
      </form>
      <p class="hint">Student: ABB-2026-004 / student123 &nbsp;|&nbsp; Admin: admin@uni.edu / admin123</p>
      </section></section>`);
    $("#hero-cta").onclick = (e) => { e.preventDefault(); $("#identifier").focus(); };
    $("#login-form").onsubmit = async (e) => {
      e.preventDefault();
      const btn = e.target.querySelector("button");
      btn.disabled = true;
      flash("Login ho raha hai...", true);
      try {
        const d = await api("/api/auth/login", {
          method: "POST",
          body: { identifier: $("#identifier").value.trim(), password: $("#password").value },
        });
        go(d.user.role === "admin" ? "/admin" : "/dashboard");
      } catch (err) {
        flash(err.message, false);
        btn.disabled = false;
      }
    };
  }

  function renderVerify() {
    setBody(`<section class="card narrow"><h2>Verify Challan</h2>
      <p class="sub">Challan number daal kar check karein ke challan genuine hai ya fake.</p>
      <form id="verify-form">
        <label>Challan number<input id="vnum" placeholder="CH-2026-0004" required></label>
        <label>Verification code (paid challan ke liye)<input id="vcode"></label>
        <button class="btn" type="submit">Verify</button>
      </form>
      <div id="vresult" style="margin-top:14px"></div>
    </section>`);
    $("#verify-form").onsubmit = async (e) => {
      e.preventDefault();
      const num = encodeURIComponent($("#vnum").value.trim());
      const code = encodeURIComponent($("#vcode").value.trim());
      $("#vresult").innerHTML = `<p class="loading">Checking...</p>`;
      try {
        const d = await api(`/api/fees/verify/${num}?code=${code}`);
        const cls = d.status === "paid" ? "ok" : "err";
        $("#vresult").innerHTML = `<div class="card ${cls}"><strong>${esc(d.status.toUpperCase())}</strong>
          <p>${esc(d.message)}</p></div>`;
      } catch (err) {
        $("#vresult").innerHTML = "";
        flash(err.message, false);
      }
    };
  }

  function renderDenied() {
    setBody(`<div class="card err"><h2>Access denied</h2>
      <p>Aap ko yeh page dekhne ki ijazat nahi hai.</p><a class="btn" href="/">Home</a></div>`);
  }
  function renderNotFound() {
    setBody(`<div class="card err"><h2>Page nahi mila</h2><a class="btn" href="/">Home</a></div>`);
  }
  function renderError() {
    setBody(`<div class="card err"><h2>Server par masla aya</h2>
      <p>Thodi dair baad dobara try karein.</p><a class="btn" href="/">Home</a></div>`);
  }

  // ---------------- Student ----------------
  async function renderStudentDashboard() {
    loading();
    const [me, ch, win, regs] = await Promise.all([
      api("/api/auth/me"), api("/api/fees/my-challan"),
      api("/api/registrations/window"), api("/api/registrations/my"),
    ]);
    const c = ch.challan;
    const registered = regs.items.filter((i) => i.status === "registered").length;
    setBody(`
      <h2>Welcome, ${esc(me.name)}</h2>
      <p class="sub">Roll: ${esc(me.roll_number)} | Semester ${me.semester}</p>
      ${me.is_defaulter ? `<div class="card err">Aap defaulter flag par hain. Registration band hai.</div>` : ""}
      <div class="grid">
        <div class="card"><h3>Fee challan</h3>
          ${c ? `<p>${esc(c.challan_number)}</p><p>PKR ${c.amount} | Due ${esc(c.due_date)}</p>
                 <span class="badge ${esc(c.status)}">${esc(c.status)}</span>` : "<p>Challan nahi mila.</p>"}
          <p><a class="btn small" href="/fees">Fee page</a></p></div>
        <div class="card"><h3>Registration window</h3>
          <span class="badge ${win.allowed ? "paid" : "generated"}">${win.allowed ? "Open for you" : "Locked"}</span>
          <p>${esc(win.message)}</p>
          <p>Aap ka slot: #${win.slot}</p>
          <p>Credits: ${win.credits_taken} / ${win.max_credits}</p>
          <p><a class="btn small" href="/register-courses">Courses</a></p></div>
        <div class="card"><h3>My courses</h3><p>${registered} registered course(s)</p>
          <p><a class="btn small" href="/my-courses">My courses</a></p></div>
        <div class="card"><h3>Exams & results</h3>
          <p><a class="btn small" href="/datesheet">Date sheet</a>
          <a class="btn small" href="/results">Results</a></p></div>
      </div>`);
  }

  async function renderFees() {
    loading();
    const d = await api("/api/fees/my-challan");
    const c = d.challan;
    if (!c) {
      setBody(`<div class="card">Challan nahi mila. Admin office se rabta karein.</div>`);
      return;
    }
    setBody(`<h2>Fee & Challan</h2>
      <div class="card">
        <p><strong>Challan:</strong> ${esc(c.challan_number)}</p>
        <p><strong>Amount:</strong> PKR ${c.amount}</p>
        <p><strong>Due date:</strong> ${esc(c.due_date)}</p>
        <p><strong>Status:</strong> <span class="badge ${esc(c.status)}">${esc(c.status)}</span></p>
        ${c.status === "paid" ? `<p><strong>Paid at:</strong> ${fmtDate(c.paid_at)}</p>
          <p><strong>Verification code:</strong> <code>${esc(c.verification_code)}</code></p>` : ""}
        ${c.status === "generated" ? `<button class="btn" id="pay-btn">Pay now (simulated)</button>` : ""}
        ${c.status === "rejected" ? `<p class="hint">Yeh challan reject ho chuka hai. Admin office se rabta karein.</p>` : ""}
      </div>`);
    const btn = $("#pay-btn");
    if (btn) {
      btn.onclick = async () => {
        btn.disabled = true;
        btn.textContent = "Processing...";
        try {
          const r = await api(`/api/fees/pay/${c.id}`, { method: "POST" });
          flash(r.message, true);
          await renderFees();
        } catch (err) {
          flash(err.message, false);
          btn.disabled = false;
          btn.textContent = "Pay now (simulated)";
        }
      };
    }
  }

  let coursePage = 1;
  function courseRow(c) {
    const canRegister = !c.my_status || c.my_status === "dropped";
    const action = canRegister
      ? `<button class="btn small" data-register="${c.id}">${c.seats_left > 0 ? "Register" : "Join waitlist"}</button>`
      : `<span class="badge ${esc(c.my_status)}">${esc(c.my_status)}</span>`;
    return `<tr><td>${esc(c.code)}</td><td>${esc(c.title)}</td><td>${c.credit_hours}</td>
      <td>${c.seats_left} / ${c.total_seats}</td><td>${esc(c.my_status || "-")}</td><td>${action}</td></tr>`;
  }

  async function renderCourses(p = coursePage) {
    coursePage = p;
    loading("Courses load ho rahe hain...");
    const [d, w] = await Promise.all([
      api(`/api/courses?page=${p}&per_page=10`), api("/api/registrations/window"),
    ]);
    const pages = Math.max(1, Math.ceil(d.total / d.per_page));
    setBody(`<h2>Course Registration</h2>
      <p class="sub">${esc(w.message)} | Credits: ${w.credits_taken} / ${w.max_credits} | Aap ka slot #${w.slot}</p>
      <div class="table-wrap"><table>
        <thead><tr><th>Code</th><th>Title</th><th>Cr</th><th>Seats left</th><th>My status</th><th></th></tr></thead>
        <tbody>${d.items.map(courseRow).join("") || `<tr><td colspan="6">Is semester ke courses nahi hain.</td></tr>`}</tbody>
      </table></div>
      <div class="pager">
        <button class="btn small" id="prev" ${p <= 1 ? "disabled" : ""}>Prev</button>
        <span>Page ${p} / ${pages}</span>
        <button class="btn small" id="next" ${p >= pages ? "disabled" : ""}>Next</button>
      </div>`);
    $("#prev").onclick = () => renderCourses(p - 1);
    $("#next").onclick = () => renderCourses(p + 1);
    document.querySelectorAll("[data-register]").forEach((btn) => {
      btn.onclick = () => registerCourse(btn);
    });
  }

  async function registerCourse(btn) {
    const original = btn.textContent;
    btn.disabled = true;
    btn.textContent = "Processing...";
    try {
      const d = await api("/api/registrations", { method: "POST", body: { course_id: Number(btn.dataset.register) } });
      flash(d.message, d.status === "registered");
      await renderCourses(coursePage);
    } catch (err) {
      flash(err.message, false);
      btn.disabled = false;
      btn.textContent = original;
    }
  }

  async function renderMyCourses() {
    loading();
    const d = await api("/api/registrations/my");
    const rows = d.items.map((r) => `<tr><td>${esc(r.course.code)}</td><td>${esc(r.course.title)}</td>
      <td>${r.course.credit_hours}</td><td><span class="badge ${esc(r.status)}">${esc(r.status)}</span></td>
      <td><button class="btn small danger" data-drop="${r.id}">Drop</button></td></tr>`).join("");
    setBody(`<h2>My Courses</h2>
      <p class="sub">Registered credits: <strong>${d.total_credits}</strong> / ${d.max_credits}</p>
      <div class="table-wrap"><table>
        <thead><tr><th>Code</th><th>Title</th><th>Cr</th><th>Status</th><th></th></tr></thead>
        <tbody>${rows || `<tr><td colspan="5">Abhi koi course nahi.</td></tr>`}</tbody>
      </table></div>`);
    document.querySelectorAll("[data-drop]").forEach((btn) => {
      btn.onclick = async () => {
        if (!confirm("Kya aap yeh course drop karna chahte hain?")) return;
        btn.disabled = true;
        try {
          const r = await api(`/api/registrations/${btn.dataset.drop}`, { method: "DELETE" });
          flash(r.message, true);
          await renderMyCourses();
        } catch (err) {
          flash(err.message, false);
          btn.disabled = false;
        }
      };
    });
  }

  async function renderDatesheet() {
    loading();
    const d = await api("/api/exams/datesheet/my");
    const rows = d.items.map((e) => `<tr>
      <td>${fmtDay(e.starts_at)}</td><td>${fmtTime(e.starts_at)}</td>
      <td>${esc(e.course_code)}</td><td>${esc(e.title)}</td><td>${esc(e.room)}</td>
      <td>${e.blocked
        ? `<span class="badge generated">${esc(e.blocked_message)}</span>`
        : `<span class="badge ${esc(e.status)}">${esc(e.status)}</span>`}</td>
      <td>${e.is_online && !e.blocked ? `<a class="btn small no-print" href="/exam/${e.id}">Take Exam</a>` : ""}</td>
    </tr>`).join("");
    setBody(`<div class="row-between"><h2>My Date Sheet</h2>
      <button class="btn no-print" onclick="window.print()">Print</button></div>
      <div class="table-wrap"><table>
        <thead><tr><th>Date</th><th>Time</th><th>Course</th><th>Exam</th><th>Room</th><th>Status</th><th></th></tr></thead>
        <tbody>${rows || `<tr><td colspan="7">Date sheet abhi publish nahi hui, ya aap ke koi exam nahi.</td></tr>`}</tbody>
      </table></div>`);
  }

  async function renderExam() {
    loading("Exam load ho raha hai...");
    let d;
    try {
      d = await api(`/api/exams/${examId}/start`, { method: "POST" });
    } catch (err) {
      setBody(`<div class="card err"><p>${esc(err.message)}</p><a class="btn" href="/datesheet">Wapas date sheet</a></div>`);
      return;
    }
    setBody(`<h2>${esc(d.exam.title)} <small class="sub">(${esc(d.exam.course_code)})</small></h2>
      <div class="card timer" id="timer">--:--</div>
      <p class="hint"><span id="save-state">Answers auto-save ho rahe hain.</span></p>
      <form id="exam-form">
        ${d.questions.map((q, i) => `<fieldset class="card q">
          <legend>Q${i + 1}. ${esc(q.text)} <small>(${q.marks} marks)</small></legend>
          ${Object.entries(q.options).map(([k, v]) => `<label class="opt">
            <input type="radio" name="q${q.id}" value="${k}" ${(d.answers || {})[String(q.id)] === k ? "checked" : ""}>
            ${esc(k.toUpperCase())}. ${esc(v)}</label>`).join("")}
        </fieldset>`).join("")}
        <button class="btn" type="submit" id="submit-btn">Submit exam</button>
      </form>`);

    const collect = () => {
      const answers = {};
      d.questions.forEach((q) => {
        const el = document.querySelector(`input[name="q${q.id}"]:checked`);
        if (el) answers[String(q.id)] = el.value;
      });
      return answers;
    };

    let submitted = false;
    let saveTimer = null;
    const saveState = (t) => { const s = $("#save-state"); if (s) s.textContent = t; };
    const saveNow = async () => {
      if (submitted) return;
      try {
        await api(`/api/exams/${examId}/save`, { method: "POST", body: { answers: collect() } });
        saveState("Saved ✓");
      } catch (err) {
        saveState("Save nahi hua");
        flash(err.message, false);
      }
    };
    $("#exam-form").addEventListener("change", () => {
      saveState("Saving...");
      clearTimeout(saveTimer);
      saveTimer = setTimeout(saveNow, 300);
    });

    const deadline = Date.now() + d.remaining_seconds * 1000;
    const timerEl = $("#timer");
    let interval = null;

    async function submit(auto) {
      if (submitted) return;
      submitted = true;
      clearInterval(interval);
      document.querySelectorAll("#exam-form input, #exam-form button").forEach((el) => (el.disabled = true));
      try {
        const r = await api(`/api/exams/${examId}/submit`, { method: "POST", body: { answers: collect() } });
        root().innerHTML = `<div class="card ok"><h2>${auto ? "Time khatam, auto-submit ho gaya" : "Submit ho gaya"}</h2>
          <p>Score: <strong>${r.score} / ${r.total}</strong></p><a class="btn" href="/results">My results</a></div>`;
      } catch (err) {
        flash(err.message, false);
        root().innerHTML += `<a class="btn" href="/datesheet">Wapas date sheet</a>`;
      }
    }

    const tick = () => {
      const left = Math.max(0, Math.round((deadline - Date.now()) / 1000));
      const m = String(Math.floor(left / 60)).padStart(2, "0");
      const s = String(left % 60).padStart(2, "0");
      timerEl.textContent = `Time left: ${m}:${s}`;
      if (left <= 0) submit(true);
    };
    tick();
    interval = setInterval(tick, 1000);

    $("#exam-form").onsubmit = (e) => {
      e.preventDefault();
      if (confirm("Kya aap exam submit karna chahte hain?")) submit(false);
    };
  }

  async function renderResults() {
    loading();
    const [list, g] = await Promise.all([api("/api/results/my"), api("/api/results/cgpa")]);
    const scale = g.scale.map((s) => `${s.grade} = ${s.points} (${s.min}% and above)`).join(", ");
    setBody(`<h2>My Results</h2>
      <div class="card"><p>Total CGPA: <span class="stat">${g.cgpa}</span></p>
        <p class="sub">Grading scale: ${esc(scale)}</p></div>
      <h3>Published exams</h3>
      <div class="table-wrap"><table>
        <thead><tr><th>Course</th><th>Exam</th><th>Marks</th><th>Total</th><th>%</th><th>Grade</th></tr></thead>
        <tbody>${list.items.map((r) => `<tr><td>${esc(r.course_code)} - ${esc(r.course_title)}</td>
          <td>${esc(r.exam_title)}</td><td>${r.marks}</td><td>${r.total_marks}</td>
          <td>${r.percentage}</td><td>${esc(r.grade)}</td></tr>`).join("") ||
          `<tr><td colspan="6">Abhi koi result publish nahi hua.</td></tr>`}</tbody>
      </table></div>
      <h3>Semester wise</h3>
      ${g.semesters.map((s) => `<div class="card"><h4>Semester ${s.semester} | GPA ${s.gpa} | Running CGPA ${s.running_cgpa}</h4>
        <table><thead><tr><th>Course</th><th>Cr</th><th>%</th><th>Grade</th><th>Points</th></tr></thead>
        <tbody>${s.courses.map((c) => `<tr><td>${esc(c.code)} - ${esc(c.title)}</td><td>${c.credits}</td>
          <td>${c.percentage}</td><td>${esc(c.grade)}</td><td>${c.points}</td></tr>`).join("")}</tbody></table></div>`).join("") ||
        `<p>Abhi koi semester result nahi.</p>`}`);
  }

  // ---------------- Admin ----------------
  async function renderAdminDashboard() {
    loading();
    const s = await api("/api/admin/stats");
    setBody(`<h2>Admin Dashboard</h2>
      <div class="grid">
        <div class="card"><p>Total students</p><span class="stat">${s.total_students}</span></div>
        <div class="card"><p>Challans paid / unpaid</p><span class="stat">${s.challans_paid} / ${s.challans_unpaid}</span></div>
        <div class="card"><p>Registrations today</p><span class="stat">${s.registrations_today}</span></div>
        <div class="card"><p>Courses nearly full (80%+)</p>
          <span class="stat">${s.courses_nearly_full.length}</span>
          <p class="sub">${esc(s.courses_nearly_full.join(", ") || "None")}</p></div>
      </div>`);
  }

  async function renderAdminCourses() {
    loading();
    const d = await api("/api/admin/courses?per_page=100");
    setBody(`<h2>Manage Courses</h2>
      <form id="course-form" class="card form-inline">
        <input id="c-code" placeholder="Code e.g. CS401" required>
        <input id="c-title" placeholder="Title" required>
        <input id="c-cr" type="number" value="3" min="1" max="6" style="width:80px">
        <input id="c-sem" type="number" value="3" min="1" style="width:80px">
        <input id="c-seats" type="number" value="30" min="1" style="width:90px">
        <button class="btn" type="submit">Add course</button>
      </form>
      <div class="table-wrap"><table>
        <thead><tr><th>Code</th><th>Title</th><th>Sem</th><th>Enrolled</th><th>Seats</th><th></th></tr></thead>
        <tbody>${d.items.map((c) => `<tr><td>${esc(c.code)}</td><td>${esc(c.title)}</td><td>${c.semester}</td>
          <td>${c.enrolled_count}</td>
          <td><input type="number" min="${c.enrolled_count}" value="${c.total_seats}" data-seats="${c.id}" style="width:90px"></td>
          <td><button class="btn small" data-save="${c.id}">Save seats</button></td></tr>`).join("")}</tbody>
      </table></div>`);
    $("#course-form").onsubmit = async (e) => {
      e.preventDefault();
      try {
        await api("/api/admin/courses", { method: "POST", body: {
          code: $("#c-code").value, title: $("#c-title").value,
          credit_hours: Number($("#c-cr").value), semester: Number($("#c-sem").value),
          total_seats: Number($("#c-seats").value) } });
        flash("Course add ho gaya.", true);
        renderAdminCourses();
      } catch (err) { flash(err.message, false); }
    };
    document.querySelectorAll("[data-save]").forEach((btn) => {
      btn.onclick = async () => {
        const id = btn.dataset.save;
        const seats = Number(document.querySelector(`[data-seats="${id}"]`).value);
        try {
          await api(`/api/admin/courses/${id}`, { method: "PATCH", body: { total_seats: seats } });
          flash("Seats update ho gayi.", true);
        } catch (err) { flash(err.message, false); }
      };
    });
  }

  let chStatus = "";
  async function renderAdminChallans() {
    loading();
    const d = await api(`/api/admin/challans?per_page=100${chStatus ? "&status=" + chStatus : ""}`);
    setBody(`<h2>Challan Management</h2>
      <div class="form-inline" style="margin-bottom:12px">
        <select id="ch-filter">
          <option value="">All</option>
          <option value="generated">Unpaid (generated)</option>
          <option value="paid">Paid</option>
          <option value="rejected">Rejected</option>
        </select>
      </div>
      <div class="table-wrap"><table>
        <thead><tr><th>Challan</th><th>Student</th><th>Amount</th><th>Status</th><th>Paid at</th><th></th></tr></thead>
        <tbody>${d.items.map((c) => `<tr><td>${esc(c.challan_number)}</td>
          <td>${esc(c.student.name)} (${esc(c.student.roll_number)})</td><td>${c.amount}</td>
          <td><span class="badge ${esc(c.status)}">${esc(c.status)}</span></td><td>${fmtDate(c.paid_at)}</td>
          <td>${c.status !== "rejected" ? `<button class="btn small danger" data-reject="${c.id}">Reject</button>` : ""}</td></tr>`).join("")}</tbody>
      </table></div>`);
    $("#ch-filter").value = chStatus;
    $("#ch-filter").onchange = (e) => { chStatus = e.target.value; renderAdminChallans(); };
    document.querySelectorAll("[data-reject]").forEach((btn) => {
      btn.onclick = async () => {
        if (!confirm("Is challan ko reject karna hai?")) return;
        try {
          await api(`/api/admin/challans/${btn.dataset.reject}/reject`, { method: "PATCH" });
          flash("Challan reject ho gaya.", true);
          renderAdminChallans();
        } catch (err) { flash(err.message, false); }
      };
    });
  }

  async function renderAdminWindow() {
    loading();
    const [w, courses] = await Promise.all([api("/api/admin/window"), api("/api/admin/courses?per_page=100")]);
    setBody(`<h2>Registration Window & Reports</h2>
      <form id="win-form" class="card form-inline">
        <label><input type="checkbox" id="w-open" ${w.is_open ? "checked" : ""}> Window open</label>
        <label>Start <input type="datetime-local" id="w-start" value="${localInput(w.start_time)}"></label>
        <label>End <input type="datetime-local" id="w-end" value="${localInput(w.end_time)}"></label>
        <button class="btn" type="submit">Save window</button>
      </form>
      <h3>Course reports</h3>
      <div class="table-wrap"><table>
        <thead><tr><th>Code</th><th>Title</th><th>Enrolled / Seats</th><th>CSV</th></tr></thead>
        <tbody>${courses.items.map((c) => `<tr><td>${esc(c.code)}</td><td>${esc(c.title)}</td>
          <td>${c.enrolled_count} / ${c.total_seats}</td>
          <td><a class="btn small" href="/api/admin/courses/${c.id}/registrations.csv">CSV</a></td></tr>`).join("")}</tbody>
      </table></div>
      <h3>Search students</h3>
      <div class="form-inline"><input id="s-q" placeholder="Name ya roll number">
        <button class="btn" id="s-go">Search</button></div>
      <div id="s-out" class="table-wrap" style="margin-top:10px"></div>`);
    $("#win-form").onsubmit = async (e) => {
      e.preventDefault();
      try {
        await api("/api/admin/window", { method: "PATCH", body: {
          is_open: $("#w-open").checked,
          start_time: $("#w-start").value || null,
          end_time: $("#w-end").value || null } });
        flash("Window save ho gayi.", true);
      } catch (err) { flash(err.message, false); }
    };
    const search = async () => {
      const d = await api(`/api/admin/students?q=${encodeURIComponent($("#s-q").value.trim())}`);
      $("#s-out").innerHTML = `<table><thead><tr><th>Name</th><th>Roll</th><th>Email</th><th>Sem</th></tr></thead>
        <tbody>${d.items.map((s) => `<tr><td>${esc(s.name)}</td><td>${esc(s.roll_number)}</td>
          <td>${esc(s.email)}</td><td>${s.semester}</td></tr>`).join("") || `<tr><td colspan="4">Koi student nahi mila.</td></tr>`}</tbody></table>`;
    };
    $("#s-go").onclick = () => search().catch((err) => flash(err.message, false));
  }

  async function renderAdminExams() {
    loading();
    const [courses, exams] = await Promise.all([api("/api/admin/courses?per_page=100"), api("/api/admin/exams")]);
    const opts = courses.items.map((c) => `<option value="${c.id}">${esc(c.code)} - ${esc(c.title)}</option>`).join("");
    setBody(`<h2>Manage Exams & Date Sheet</h2>
      <div class="card"><h3>Date sheet entry add karein</h3>
        <form id="ex-form" class="form-inline">
          <select id="ex-course">${opts}</select>
          <select id="ex-type"><option value="midterm">Midterm</option><option value="final">Final</option></select>
          <input id="ex-title" placeholder="Title (optional)">
          <input id="ex-start" type="datetime-local" required>
          <input id="ex-dur" type="number" value="90" min="10" style="width:90px">
          <input id="ex-room" placeholder="Room / Hall" required>
          <button class="btn" type="submit">Add entry</button>
        </form></div>
      <div class="card"><h3>Online MCQ exam</h3>
        <form id="quiz-form">
          <div class="form-inline">
            <select id="q-course">${opts}</select>
            <input id="q-title" placeholder="Title" required>
            <input id="q-open" type="datetime-local" required>
            <input id="q-close" type="datetime-local" required>
            <input id="q-dur" type="number" value="15" style="width:90px">
          </div>
          <textarea id="q-json" rows="6" placeholder='[{"text":"...","a":"..","b":"..","c":"..","d":"..","correct":"b","marks":1}]'></textarea>
          <button class="btn" type="submit">Create online exam (min 10 questions)</button>
        </form></div>
      <div class="card">
        <div class="row-between"><h3>Date sheet</h3>
          <button class="btn" id="pub-btn">Publish date sheet</button></div>
        <div class="table-wrap" style="margin:0"><table>
          <thead><tr><th>Course</th><th>Exam</th><th>Starts</th><th>Min</th><th>Room</th><th>Status</th><th></th></tr></thead>
          <tbody>${exams.items.map((e) => `<tr><td>${esc(e.course_code)}</td><td>${esc(e.title)}</td>
            <td>${fmtDate(e.starts_at)}</td><td>${e.duration_minutes}</td><td>${esc(e.room)}</td>
            <td><span class="badge ${e.revised ? "Revised" : (e.is_datesheet_published ? "Scheduled" : "")}">
              ${e.revised ? "Revised" : (e.is_datesheet_published ? "Published" : "Draft")}</span></td>
            <td>${e.is_online ? "Online" : `<button class="btn small" data-time="${e.starts_at}" data-id="${e.id}">Change time</button>`}</td>
          </tr>`).join("")}</tbody>
        </table></div>
      </div>`);

    $("#ex-form").onsubmit = async (e) => {
      e.preventDefault();
      try {
        await api("/api/admin/exams", { method: "POST", body: {
          course_id: Number($("#ex-course").value), type: $("#ex-type").value,
          title: $("#ex-title").value, starts_at: $("#ex-start").value,
          duration_minutes: Number($("#ex-dur").value), room: $("#ex-room").value } });
        flash("Date sheet entry add ho gayi.", true);
        renderAdminExams();
      } catch (err) { flash(err.message, false); }
    };
    $("#quiz-form").onsubmit = async (e) => {
      e.preventDefault();
      let questions;
      try { questions = JSON.parse($("#q-json").value || "[]"); }
      catch (err) { return flash("Questions JSON sahi format mein nahi hai.", false); }
      try {
        await api("/api/admin/exams", { method: "POST", body: {
          is_online: true, course_id: Number($("#q-course").value), title: $("#q-title").value,
          opens_at: $("#q-open").value, closes_at: $("#q-close").value,
          duration_minutes: Number($("#q-dur").value), questions } });
        flash("Online exam ban gaya.", true);
        renderAdminExams();
      } catch (err) { flash(err.message, false); }
    };
    $("#pub-btn").onclick = async () => {
      try {
        const r = await api("/api/admin/datesheet/publish", { method: "PATCH" });
        flash(r.message, true);
        renderAdminExams();
      } catch (err) { flash(err.message, false); }
    };
    document.querySelectorAll("[data-time]").forEach((btn) => {
      btn.onclick = async () => {
        const starts = prompt("Naya start time (YYYY-MM-DDTHH:MM)", localInput(btn.dataset.time));
        if (!starts) return;
        try {
          await api(`/api/admin/exams/${btn.dataset.id}`, { method: "PATCH", body: { starts_at: starts } });
          flash("Time update ho gaya. Agar date sheet published thi to entry Revised ho gayi.", true);
          renderAdminExams();
        } catch (err) { flash(err.message, false); }
      };
    });
  }

  async function renderAdminResults() {
    loading();
    const exams = await api("/api/admin/exams");
    setBody(`<h2>Results</h2>
      <div class="form-inline" style="margin-bottom:12px">
        <select id="r-exam">${exams.items.map((e) => `<option value="${e.id}">${esc(e.course_code)} - ${esc(e.title)}</option>`).join("")}</select>
        <button class="btn" id="r-pub">Publish results</button>
        <a class="btn" id="r-csv" href="#">Export CSV</a>
      </div>
      <div id="r-stats" class="card"></div>
      <div class="table-wrap" id="r-table"></div>`);

    const load = async () => {
      const id = $("#r-exam").value;
      $("#r-csv").href = `/api/admin/results/export.csv?exam_id=${id}`;
      const [st, list] = await Promise.all([
        api(`/api/admin/results/stats?exam_id=${id}`), api(`/api/admin/results?exam_id=${id}`),
      ]);
      $("#r-stats").innerHTML = `<p>Students: ${st.count} | Average: ${st.average}% | Highest: ${st.highest}% | Lowest: ${st.lowest}%</p>`;
      $("#r-table").innerHTML = `<table><thead><tr><th>Student</th><th>Roll</th><th>Marks</th><th>Total</th><th>Grade</th><th>Published</th><th>Correct mark</th></tr></thead>
        <tbody>${list.items.map((r) => `<tr><td>${esc(r.name)}</td><td>${esc(r.roll_number)}</td>
          <td>${r.marks}</td><td>${r.total_marks}</td><td>${esc(r.grade)}</td><td>${r.published ? "Yes" : "No"}</td>
          <td><input type="number" min="0" max="${r.total_marks}" value="${r.marks}" id="m-${r.id}" style="width:80px">
          <button class="btn small" data-fix="${r.id}">Save</button></td></tr>`).join("") ||
          `<tr><td colspan="7">Abhi koi result nahi.</td></tr>`}</tbody></table>`;
      document.querySelectorAll("[data-fix]").forEach((btn) => {
        btn.onclick = async () => {
          try {
            await api(`/api/admin/results/${btn.dataset.fix}`, { method: "PATCH",
              body: { marks: Number(document.getElementById("m-" + btn.dataset.fix).value) } });
            flash("Mark correct ho gaya. GPA/CGPA automatically update ho jayenge.", true);
            load();
          } catch (err) { flash(err.message, false); }
        };
      });
    };
    $("#r-exam").onchange = () => load().catch((err) => flash(err.message, false));
    $("#r-pub").onclick = async () => {
      try {
        const r = await api("/api/admin/results/publish", { method: "PATCH", body: { exam_id: Number($("#r-exam").value) } });
        flash(r.message, true);
        load();
      } catch (err) { flash(err.message, false); }
    };
    await load();
  }

  // ---------------- Router ----------------
  const PAGES = {
    login: renderLogin, verify: renderVerify, denied: renderDenied,
    notfound: renderNotFound, error: renderError,
    student_dashboard: renderStudentDashboard, fees: renderFees, courses: () => renderCourses(1),
    my_courses: renderMyCourses, datesheet: renderDatesheet, exam: renderExam, results: renderResults,
    admin_dashboard: renderAdminDashboard, admin_courses: renderAdminCourses,
    admin_challans: renderAdminChallans, admin_window: renderAdminWindow,
    admin_exams: renderAdminExams, admin_results: renderAdminResults,
  };

  document.addEventListener("DOMContentLoaded", () => {
    const logout = document.getElementById("logout-btn");
    if (logout) {
      logout.onclick = async () => {
        try { await api("/api/auth/logout", { method: "POST" }); } catch (_) { /* ignore */ }
        go("/login");
      };
    }
    const fn = PAGES[page];
    if (!fn) return;
    Promise.resolve()
      .then(fn)
      .catch((err) => {
        setBody(`<div class="card err"><p>${esc(err.message)}</p>
          <p><button class="btn small" onclick="location.reload()">Dobara try karein</button></p></div>`);
      });
  });
})();
