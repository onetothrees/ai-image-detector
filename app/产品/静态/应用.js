// 权先生 AI 图片鉴别器：拖图 -> 看结论（大白话）-> 导出。
// 文件名只用于界面识别与导出命名，绝不参与判定（后端检测只收图片字节）。
"use strict";
const 令牌 = window.__访问令牌__ || new URLSearchParams(location.search).get("token") || "";
const 拖拽区 = document.getElementById("拖拽区");
const 文件选择 = document.getElementById("文件选择");
const 结果区 = document.getElementById("结果区");
const 批量导出区 = document.getElementById("批量导出");
const 已完成 = [];  // {文件, 显示名, 结果}，供导出

const 大白话 = {
  "AI生成": ["这张图是 AI 生成", "AI"],
  "相机原图": ["这张图是相机拍的", "真实"],
  "非AI数字图像": ["这张图不是 AI 做的", "真实"],
  "真实图像（相机原图与非AI数字图像未能区分）": ["这张图看起来是真实图片", "真实"],
  "疑似AI编辑或不确定": ["这张图可能被 AI 改过", "不确定"],
};
const 把握话 = { "高": "把握比较大", "中": "比较有把握，但不是百分之百", "低": "把握不大，建议人工再看一眼" };
const 人话补充 = {
  "AI生成": "画面或文件记录里有 AI 生成的痕迹。",
  "相机原图": "画面和拍摄信息都像相机直接拍的。",
  "非AI数字图像": "更像截图或普通软件做出的图，没有 AI 生成痕迹。",
  "真实图像（相机原图与非AI数字图像未能区分）": "没看出 AI 生成的痕迹，但分不清是相机原图还是截图一类。",
  "疑似AI编辑或不确定": "有些地方对不上，可能是 AI 改过，也可能是看错了。",
};

拖拽区.addEventListener("click", () => 文件选择.click());
拖拽区.addEventListener("keydown", (e) => { if (e.key === "Enter" || e.key === " ") 文件选择.click(); });
["dragenter", "dragover"].forEach((名) => 拖拽区.addEventListener(名, (e) => {
  e.preventDefault(); 拖拽区.classList.add("拖入中");
}));
["dragleave", "drop"].forEach((名) => 拖拽区.addEventListener(名, (e) => {
  e.preventDefault(); 拖拽区.classList.remove("拖入中");
}));
拖拽区.addEventListener("drop", (e) => 处理文件([...e.dataTransfer.files]));
文件选择.addEventListener("change", () => { 处理文件([...文件选择.files]); 文件选择.value = ""; });

const 关于弹层 = document.getElementById("关于弹层");
document.getElementById("关于按钮").addEventListener("click", () => { 关于弹层.hidden = false; });
document.getElementById("关于关闭").addEventListener("click", () => { 关于弹层.hidden = true; });
关于弹层.addEventListener("click", (e) => { if (e.target === 关于弹层) 关于弹层.hidden = true; });
document.addEventListener("keydown", (e) => { if (e.key === "Escape") 关于弹层.hidden = true; });

function 转义(文本) {
  const 元素 = document.createElement("div");
  元素.textContent = String(文本 ?? "");
  return 元素.innerHTML;
}

async function 处理文件(文件列表) {
  for (const 文件 of 文件列表) {
    const 卡 = document.createElement("article");
    卡.className = "玻璃 结果卡";
    const 预览地址 = URL.createObjectURL(文件);
    卡.innerHTML = `<img class="预览" alt="待检测图片预览" src="${预览地址}">
      <p class="文件名">${转义(文件.name)}</p>
      <p class="一句话">正在看这张图…</p>`;
    结果区.prepend(卡);
    try {
      const 表单 = new FormData();
      表单.append("image", 文件);
      const 响应 = await fetch("/api/detect", {
        method: "POST", headers: { "X-Access-Token": 令牌 }, body: 表单,
      });
      const 数据 = await 响应.json();
      if (!数据.成功) throw new Error(数据.错误 || `检测失败（HTTP ${响应.status}）`);
      const 条目 = { 文件, 显示名: 文件.name, 结果: 数据.结果 };
      已完成.push(条目);
      渲染结果(卡, 预览地址, 条目);
      更新批量区();
    } catch (错误) {
      卡.classList.add("错误卡");
      卡.querySelector(".一句话").textContent = `这张没看成：${错误.message}`;
    }
  }
}

function 更新批量区() {
  批量导出区.hidden = 已完成.length < 2;
  document.getElementById("批量计数").textContent = `已鉴别 ${已完成.length} 张`;
}

function 渲染结果(卡, 预览地址, 条目) {
  const 结果 = 条目.结果;
  const [人话, 方向类] = 大白话[结果.结论] || [结果.结论, "不确定"];
  // 把握条位置：以像素分数为底，强/中元数据证据定方向时校正到对应端，避免与结论矛盾
  let 位置 = Math.round((结果.AI概率_像素 ?? 0.5) * 100);
  if (方向类 === "AI" && 位置 < 55) 位置 = 结果.可靠性 === "高" ? 92 : 75;
  if (方向类 === "真实" && 位置 > 45) 位置 = 25;
  if (方向类 === "不确定") 位置 = Math.max(35, Math.min(65, 位置));
  const 证据 = 结果.证据清单.map((项) =>
    `<p class="证据项"><strong>${转义(项.名称)}</strong> · 方向 ${转义(项.方向)} · 强度 ${转义(项.强度)}<br>${转义(项.说明)}</p>`).join("");
  const 边界 = 结果.能力边界.map((句) => `<p class="证据项">${转义(句)}</p>`).join("");
  const 模型 = 结果.模型版本 || {};
  卡.innerHTML = `<img class="预览" alt="已检测图片预览" src="${预览地址}">
    <p class="文件名">${转义(条目.显示名)}</p>
    <p class="结论大字 ${方向类}">${转义(人话)}</p>
    <p class="一句话">${转义(把握话[结果.可靠性] || "")}。${转义(人话补充[结果.结论] || "")}</p>
    <div class="把握条"><i style="width:${位置}%"></i></div>
    <div class="把握标签"><span>像真实照片</span><span>像 AI 生成</span></div>
    <div class="卡内导出"><span class="导出标签">导出这张的鉴别结果</span>
      <button class="胶囊" data-单导出="jpg">导出为 JPG 图片</button>
      <button class="胶囊" data-单导出="png">导出为 PNG 图片</button>
      <button class="胶囊" data-单导出="docx">导出为 Word</button>
      <button class="胶囊" data-单导出="pdf">导出为 PDF</button>
      <button class="胶囊" data-单导出="txt">导出为 TXT</button>
    </div>
    <details class="明细"><summary>为什么这么判断（证据明细）</summary>
      <p class="证据项">专业口径结论：${转义(结果.结论)}；方向：${转义(结果.方向)}；
      可靠性：${转义(结果.可靠性)}。${转义(结果.可靠性标注)}<br>${转义(结果.理由)}</p>${证据}${边界}
      <p class="元信息">${转义(结果.图片信息.格式)} · ${结果.图片信息.宽度}×${结果.图片信息.高度}
      · 耗时 ${结果.耗时秒} 秒<br>模型：${转义(模型.名称 || "")} ${转义(模型.版本 || "")}
      （${转义(模型.版本日期 || "")}）· 设备 ${转义(模型.推理设备 || "")}</p>
      ${模型.署名 ? `<p class="元信息">${转义(模型.署名)}</p>` : ""}
    </details>`;
  卡.querySelectorAll("[data-单导出]").forEach((按钮) =>
    按钮.addEventListener("click", () => 导出([条目], 按钮.dataset.单导出, "single", 按钮)));
}

document.querySelectorAll("[data-导出]").forEach((按钮) =>
  按钮.addEventListener("click", () => {
    const [模式, 格式] = 按钮.dataset.导出.split(":");
    导出(已完成, 格式, 模式, 按钮);
  }));

async function 导出(条目列表, 格式, 模式, 按钮) {
  const 原文 = 按钮.textContent;
  按钮.textContent = "生成中…"; 按钮.disabled = true;
  try {
    const 表单 = new FormData();
    表单.append("format", 格式);
    表单.append("mode", 模式);
    表单.append("payload", JSON.stringify(
      条目列表.map((项) => ({ 显示名: 项.显示名, 结果: 项.结果 }))));
    条目列表.forEach((项) => 表单.append("image", 项.文件, 项.显示名));
    const 响应 = await fetch("/api/export", {
      method: "POST", headers: { "X-Access-Token": 令牌 }, body: 表单,
    });
    if (!响应.ok) {
      const 数据 = await 响应.json().catch(() => ({}));
      throw new Error(数据.错误 || `导出失败（HTTP ${响应.status}）`);
    }
    const 处置 = 响应.headers.get("Content-Disposition") || "";
    const 匹配 = 处置.match(/filename\*=UTF-8''([^;]+)/);
    const 文件名 = 匹配 ? decodeURIComponent(匹配[1]) : `权先生-鉴别结果.${格式}`;
    const 地址 = URL.createObjectURL(await 响应.blob());
    const 链接 = document.createElement("a");
    链接.href = 地址; 链接.download = 文件名; 链接.click();
    setTimeout(() => URL.revokeObjectURL(地址), 4000);
  } catch (错误) {
    alert(错误.message);
  } finally {
    按钮.textContent = 原文; 按钮.disabled = false;
  }
}
