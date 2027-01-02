//! P1/P2 页面视图：把服务端 JSON 容错解析为强类型视图（缺字段不 panic，按空值 / 默认展示）。
//!
//! 离线演示数据（`demo_p12`）构造的是同一套视图结构，所以页面绘制只有一份代码：
//! 真实连接时视图来自 `RemoteData` / 各 `Load*` 事件，未连接时来自 `demo_p12`。

use serde_json::Value;

fn s_of(v: &Value, key: &str) -> String {
    match v.get(key) {
        Some(Value::String(s)) => s.clone(),
        Some(Value::Number(n)) => n.to_string(),
        Some(Value::Bool(b)) => b.to_string(),
        _ => String::new(),
    }
}

fn num_of(v: &Value, key: &str) -> u64 {
    v.get(key).and_then(Value::as_u64).unwrap_or(0)
}

fn f_of(v: &Value, key: &str) -> f64 {
    v.get(key).and_then(Value::as_f64).unwrap_or(0.0)
}

fn bool_of(v: &Value, key: &str) -> bool {
    v.get(key).and_then(Value::as_bool).unwrap_or(false)
}

fn arr_s(v: &Value, key: &str) -> Vec<String> {
    v.get(key)
        .and_then(Value::as_array)
        .map(|arr| {
            arr.iter()
                .filter_map(|x| x.as_str().map(str::to_owned))
                .collect()
        })
        .unwrap_or_default()
}

fn get<'a>(v: &'a Value, path: &[&str]) -> Option<&'a Value> {
    let mut cur = v;
    for k in path {
        cur = cur.get(*k)?;
    }
    Some(cur)
}

fn sub_str(v: &Value, path: &[&str]) -> String {
    get(v, path)
        .and_then(Value::as_str)
        .unwrap_or("")
        .to_owned()
}

fn sub_bool(v: &Value, key: &str) -> bool {
    get(v, &["ai_info"])
        .map(|a| bool_of(a, key))
        .unwrap_or(false)
}

fn sub_ai(v: &Value, key: &str) -> String {
    get(v, &["ai_info"])
        .map(|a| s_of(a, key))
        .unwrap_or_default()
}

/// 数字格式：整数不带小数点，其余保留一位。
pub fn fmt_num(v: f64) -> String {
    if (v - v.round()).abs() < 1e-9 {
        format!("{}", v.round() as i64)
    } else {
        format!("{v:.1}")
    }
}

fn fmt_bytes(n: u64) -> String {
    if n >= 1024 * 1024 {
        format!("{:.1} MiB", n as f64 / (1024.0 * 1024.0))
    } else if n >= 1024 {
        format!("{:.1} KiB", n as f64 / 1024.0)
    } else {
        format!("{n} B")
    }
}

// ---------------------------------------------------------------------------
// D-09 出处簿
// ---------------------------------------------------------------------------

/// 核验记录（只追加）。
#[derive(Clone, Debug, Default, PartialEq)]
pub struct VerificationView {
    /// 方式（服务端枚举值）。
    pub method: String,
    /// 结果。
    pub result: String,
    /// 核验人。
    pub verified_by: String,
    /// 核验时间。
    pub verified_at: String,
    /// 备注。
    pub note: String,
}

/// 出处条目视图（`SourceOut`）。
#[derive(Clone, Debug, Default, PartialEq)]
pub struct SourceView {
    /// ID。
    pub id: String,
    /// 名称。
    pub name: String,
    /// 等级（A/B/C）。
    pub level: String,
    /// 来源类型（textbook / curriculum_standard / …）。
    pub source_type: String,
    /// 审核状态。
    pub status: String,
    /// 使用范围（local_only / personal / global）。
    pub usage_scope: String,
    /// 版本。
    pub version: String,
    /// 定位：页码。
    pub loc_page: String,
    /// 定位：题号。
    pub loc_question_no: String,
    /// 定位：章。
    pub loc_chapter: String,
    /// 定位：节。
    pub loc_section: String,
    /// 定位：条 / 款。
    pub loc_clause: String,
    /// 定位：备注。
    pub loc_note: String,
    /// URL。
    pub url: String,
    /// 获取时间。
    pub retrieved_at: String,
    /// 录入人。
    pub entered_by: String,
    /// 审核人。
    pub reviewed_by: String,
    /// 许可备注。
    pub license_note: String,
    /// AI 生成标记。
    pub ai_generated: bool,
    /// AI 模型。
    pub ai_model: String,
    /// 提示词版本。
    pub ai_prompt: String,
    /// 核验记录。
    pub verifications: Vec<VerificationView>,
    /// 更新时间。
    pub updated_at: String,
}

/// 解析 `SourceOut`（缺 `id` 返回 None）。
pub fn parse_source(v: &Value) -> Option<SourceView> {
    let id = s_of(v, "id");
    if id.is_empty() {
        return None;
    }
    let loc = |k: &str| sub_str(v, &["locator", k]);
    let verifications = v
        .get("verification_records")
        .and_then(Value::as_array)
        .map(|arr| {
            arr.iter()
                .map(|r| VerificationView {
                    method: s_of(r, "method"),
                    result: s_of(r, "result"),
                    verified_by: s_of(r, "verified_by"),
                    verified_at: s_of(r, "verified_at"),
                    note: s_of(r, "note"),
                })
                .collect()
        })
        .unwrap_or_default();
    Some(SourceView {
        id,
        name: s_of(v, "name"),
        level: s_of(v, "level"),
        source_type: s_of(v, "source_type"),
        status: s_of(v, "status"),
        usage_scope: s_of(v, "usage_scope"),
        version: s_of(v, "version"),
        loc_page: loc("page"),
        loc_question_no: loc("question_no"),
        loc_chapter: loc("chapter"),
        loc_section: loc("section"),
        loc_clause: loc("clause"),
        loc_note: loc("note"),
        url: s_of(v, "url"),
        retrieved_at: s_of(v, "retrieved_at"),
        entered_by: s_of(v, "entered_by"),
        reviewed_by: s_of(v, "reviewed_by"),
        license_note: s_of(v, "license_note"),
        ai_generated: sub_bool(v, "generated"),
        ai_model: sub_ai(v, "model"),
        ai_prompt: sub_ai(v, "prompt_version"),
        verifications,
        updated_at: s_of(v, "updated_at"),
    })
}

/// 来源类型中文名。
pub fn source_type_zh(t: &str) -> &'static str {
    match t {
        "curriculum_standard" => "课标",
        "textbook" => "教材",
        "study_guide" => "教辅",
        "gaokao_real" => "高考真题",
        "user_upload" => "用户上传",
        "web" => "网络",
        "self_authored" => "自建",
        "ai_generated" => "AI 生成",
        _ => "其他",
    }
}

/// 使用范围中文名。
pub fn scope_zh(s: &str) -> &'static str {
    match s {
        "local_only" => "仅本地",
        "personal" => "个人库",
        "global" => "总库（可公开）",
        _ => "未设置",
    }
}

/// 核验方式中文名。
pub fn method_zh(m: &str) -> &'static str {
    match m {
        "independent_recalculation" => "独立验算",
        "cross_source_agreement" => "交叉来源一致",
        "textbook_cross_check" => "教材对照",
        "manual_review" => "人工复核",
        _ => "其他",
    }
}

// ---------------------------------------------------------------------------
// D-10 教学路径配置
// ---------------------------------------------------------------------------

/// 册次规则。
#[derive(Clone, Debug, Default, PartialEq)]
pub struct VolumeRuleView {
    /// 册次。
    pub volume: String,
    /// 教学路径（normal / skip / pending）。
    pub path: String,
    /// 备注。
    pub note: String,
}

/// 节点覆盖。
#[derive(Clone, Debug, Default, PartialEq)]
pub struct OverrideView {
    /// 节点 ID。
    pub node_id: String,
    /// 节点名（真实模式下从节点列表解析，未找到为空）。
    pub node_name: String,
    /// 教学路径。
    pub path: String,
    /// 备注。
    pub note: String,
}

/// 教学路径配置视图（`TeachingPathOut`）。
#[derive(Clone, Debug, Default, PartialEq)]
pub struct TeachingPathView {
    /// ID。
    pub id: String,
    /// 名称。
    pub name: String,
    /// 学科。
    pub subject: String,
    /// 学段。
    pub stage: String,
    /// 说明。
    pub description: String,
    /// 册次规则。
    pub volume_rules: Vec<VolumeRuleView>,
    /// 节点覆盖。
    pub node_overrides: Vec<OverrideView>,
    /// 是否默认。
    pub is_default: bool,
    /// 状态（draft / active / archived）。
    pub status: String,
    /// 版本。
    pub version: u64,
    /// 更新时间。
    pub updated_at: String,
}

/// 解析 `TeachingPathOut`；`node_names` 用于把节点 ID 映射成名称。
pub fn parse_teaching_path(v: &Value, node_names: &[(String, String)]) -> Option<TeachingPathView> {
    let id = s_of(v, "id");
    if id.is_empty() {
        return None;
    }
    let volume_rules = v
        .get("volume_rules")
        .and_then(Value::as_array)
        .map(|arr| {
            arr.iter()
                .map(|r| VolumeRuleView {
                    volume: s_of(r, "volume"),
                    path: s_of(r, "teaching_path"),
                    note: s_of(r, "note"),
                })
                .collect()
        })
        .unwrap_or_default();
    let node_overrides = v
        .get("node_overrides")
        .and_then(Value::as_array)
        .map(|arr| {
            arr.iter()
                .map(|r| {
                    let node_id = s_of(r, "node_id");
                    let name = node_names
                        .iter()
                        .find(|(k, _)| *k == node_id)
                        .map(|(_, n)| n.clone())
                        .unwrap_or_default();
                    OverrideView {
                        node_id,
                        node_name: name,
                        path: s_of(r, "teaching_path"),
                        note: s_of(r, "note"),
                    }
                })
                .collect()
        })
        .unwrap_or_default();
    Some(TeachingPathView {
        id,
        name: s_of(v, "name"),
        subject: s_of(v, "subject"),
        stage: s_of(v, "stage"),
        description: s_of(v, "description"),
        volume_rules,
        node_overrides,
        is_default: bool_of(v, "is_default"),
        status: s_of(v, "status"),
        version: num_of(v, "version"),
        updated_at: s_of(v, "updated_at"),
    })
}

/// `apply-preview` 预览的单个节点变更。
#[derive(Clone, Debug, Default, PartialEq)]
pub struct PreviewNodeView {
    /// 节点 ID。
    pub node_id: String,
    /// 节点名。
    pub name: String,
    /// 现路径。
    pub from_path: String,
    /// 预览结果。
    pub to_path: String,
    /// 是否变更。
    pub changed: bool,
    /// 依据（册次 / 节点覆盖）。
    pub basis: String,
}

/// `POST /teaching-paths/{id}/apply-preview` 结果。
#[derive(Clone, Debug, Default, PartialEq)]
pub struct PreviewView {
    /// 将变更数。
    pub would_change: u32,
    /// 不变数。
    pub unchanged: u32,
    /// 节点列表。
    pub nodes: Vec<PreviewNodeView>,
}

/// 解析 `ApplyPreviewOut`。
pub fn parse_preview(v: &Value) -> PreviewView {
    let nodes = v
        .get("nodes")
        .and_then(Value::as_array)
        .map(|arr| {
            arr.iter()
                .map(|n| {
                    let from_path = s_of(n, "from_path");
                    let to_path = s_of(n, "to_path");
                    let to_note = s_of(n, "to_note");
                    let changed = bool_of(n, "changed");
                    // 依据：优先用 to_note（服务端规则备注），否则按规则类型给出口径。
                    let basis = if !to_note.is_empty() {
                        format!("{to_note} · {}", path_zh(&to_path))
                    } else if changed {
                        "册次规则".to_owned()
                    } else {
                        "无需变更".to_owned()
                    };
                    PreviewNodeView {
                        node_id: s_of(n, "node_id"),
                        name: s_of(n, "name"),
                        from_path,
                        to_path,
                        changed,
                        basis,
                    }
                })
                .collect()
        })
        .unwrap_or_default();
    PreviewView {
        would_change: num_of(v, "would_change") as u32,
        unchanged: num_of(v, "unchanged") as u32,
        nodes,
    }
}

/// `POST /teaching-paths/{id}/apply` 结果。
#[derive(Clone, Debug, Default, PartialEq)]
pub struct AppliedView {
    /// 已应用变更数。
    pub applied: u32,
    /// 不变数。
    pub unchanged: u32,
    /// 配置新版本号。
    pub version: u64,
    /// 逐节点变更（name / from / to）。
    pub nodes: Vec<(String, String, String)>,
}

/// 解析 `ApplyResultOut`。
pub fn parse_applied(v: &Value) -> AppliedView {
    let nodes = v
        .get("nodes")
        .and_then(Value::as_array)
        .map(|arr| {
            arr.iter()
                .filter(|n| bool_of(n, "changed"))
                .map(|n| (s_of(n, "name"), s_of(n, "from_path"), s_of(n, "to_path")))
                .collect()
        })
        .unwrap_or_default();
    AppliedView {
        applied: num_of(v, "applied") as u32,
        unchanged: num_of(v, "unchanged") as u32,
        version: num_of(v, "version"),
        nodes,
    }
}

/// 教学路径标记中文名（在学 / 跳过 / 待补）。
pub fn path_zh(p: &str) -> &'static str {
    match p {
        "skip" => "跳过",
        "pending" => "待补",
        _ => "在学",
    }
}

// ---------------------------------------------------------------------------
// D-11 知识库管理
// ---------------------------------------------------------------------------

/// 知识节点视图（`KnowledgeNodeOut` 中控制台用到的字段）。
#[derive(Clone, Debug, Default, PartialEq)]
pub struct KnowledgeNodeView {
    /// ID。
    pub id: String,
    /// 名称。
    pub name: String,
    /// 节点类型。
    pub node_type: String,
    /// 学科。
    pub subject: String,
    /// 学段。
    pub stage: String,
    /// 教学路径（normal / skip / pending）。
    pub teaching_path: String,
    /// 状态。
    pub status: String,
    /// 版本。
    pub version: u64,
    /// 父节点。
    pub parent_id: String,
    /// 简介 / 备注（description.note）。
    pub note: String,
    /// 概念（description.concept）。
    pub concept: String,
    /// 册次（volume）。
    pub volume: String,
    /// 更新时间。
    pub updated_at: String,
}

/// 解析 `KnowledgeNodeOut`。
pub fn parse_knowledge_node(v: &Value) -> Option<KnowledgeNodeView> {
    let id = s_of(v, "id");
    if id.is_empty() {
        return None;
    }
    Some(KnowledgeNodeView {
        id,
        name: s_of(v, "name"),
        node_type: s_of(v, "node_type"),
        subject: s_of(v, "subject"),
        stage: s_of(v, "stage"),
        teaching_path: s_of(v, "teaching_path"),
        status: s_of(v, "status"),
        version: num_of(v, "version"),
        parent_id: s_of(v, "parent_id"),
        note: sub_str(v, &["description", "note"]),
        concept: sub_str(v, &["description", "concept"]),
        volume: s_of(v, "volume"),
        updated_at: s_of(v, "updated_at"),
    })
}

/// 知识关系视图（`KnowledgeEdgeOut`）。
#[derive(Clone, Debug, Default, PartialEq)]
pub struct EdgeView {
    /// ID。
    pub id: String,
    /// 起点节点。
    pub from: String,
    /// 终点节点。
    pub to: String,
    /// 关系类型。
    pub relation_type: String,
    /// 说明。
    pub description: String,
}

/// 解析 `KnowledgeEdgeOut`。
pub fn parse_edge(v: &Value) -> Option<EdgeView> {
    let id = s_of(v, "id");
    if id.is_empty() {
        return None;
    }
    Some(EdgeView {
        id,
        from: s_of(v, "from_node_id"),
        to: s_of(v, "to_node_id"),
        relation_type: s_of(v, "relation_type"),
        description: s_of(v, "description"),
    })
}

/// 关系类型中文名。
pub fn relation_zh(t: &str) -> &'static str {
    match t {
        "contains" => "包含",
        "prerequisite" => "前置",
        "successor" => "后继",
        "easily_confused" => "易混",
        "cross_chapter_same_origin" => "跨章同源",
        "method_related" => "方法关联",
        _ => "关联",
    }
}

/// 关系类型 6 类（与 `RelationType` 枚举一致，顺序固定）。
pub const RELATION_TYPES: [&str; 6] = [
    "prerequisite",
    "contains",
    "successor",
    "easily_confused",
    "cross_chapter_same_origin",
    "method_related",
];

// ---------------------------------------------------------------------------
// D-12 题库管理 / D-13 万卷库·题型卡
// ---------------------------------------------------------------------------

/// 采分点视图。
#[derive(Clone, Debug, Default, PartialEq)]
pub struct RubricPointView {
    /// 分值。
    pub points: String,
    /// 描述。
    pub description: String,
}

/// 题目视图（`QuestionOut`）。
#[derive(Clone, Debug, Default, PartialEq)]
pub struct QuestionView {
    /// ID。
    pub id: String,
    /// 学科。
    pub subject: String,
    /// 题型。
    pub question_form: String,
    /// 难度。
    pub difficulty: String,
    /// 状态。
    pub status: String,
    /// 归属。
    pub ownership: String,
    /// 题干。
    pub stem_text: String,
    /// 题干 LaTeX。
    pub stem_latex: Vec<String>,
    /// 题干图形引用（`stem.figure_refs`）。
    pub stem_figure_refs: Vec<String>,
    /// 选项。
    pub options: Vec<(String, String)>,
    /// 答案。
    pub answer: String,
    /// 解析步骤。
    pub analysis_steps: Vec<String>,
    /// 解析备注。
    pub analysis_note: String,
    /// 细则 ID。
    pub rubric_id: String,
    /// 细则满分。
    pub rubric_total: String,
    /// 采分点。
    pub rubric_points: Vec<RubricPointView>,
    /// 知识点。
    pub knowledge_points: Vec<String>,
    /// 题型。
    pub question_types: Vec<String>,
    /// 思考方式。
    pub thinking_methods: Vec<String>,
    /// 出处。
    pub sources: Vec<String>,
    /// 变式父题。
    pub parent_id: String,
    /// 变式类型。
    pub variation_type: String,
    /// 改动说明。
    pub change_note: String,
    /// AI 生成。
    pub ai_generated: bool,
    /// AI 模型。
    pub ai_model: String,
    /// 提示词版本。
    pub ai_prompt: String,
    /// AI 人工复核。
    pub ai_validated: Option<bool>,
    /// 内容哈希。
    pub content_hash: String,
    /// 版本。
    pub version: u64,
    /// 更新时间。
    pub updated_at: String,
    /// 创建时间。
    pub created_at: String,
}

/// 解析 `QuestionOut`。
pub fn parse_question(v: &Value) -> Option<QuestionView> {
    let id = s_of(v, "id");
    if id.is_empty() {
        return None;
    }
    let options = v
        .get("options")
        .and_then(Value::as_array)
        .map(|arr| {
            arr.iter()
                .map(|o| (s_of(o, "key"), s_of(o, "content")))
                .collect()
        })
        .unwrap_or_default();
    let analysis_steps = v
        .get("analysis")
        .and_then(|a| a.get("steps"))
        .and_then(Value::as_array)
        .map(|arr| {
            arr.iter()
                .map(|s| {
                    let content = s_of(s, "content");
                    let basis = s_of(s, "basis");
                    if basis.is_empty() {
                        content
                    } else {
                        format!("{content}（依据：{basis}）")
                    }
                })
                .collect()
        })
        .unwrap_or_default();
    let rubric_points = v
        .get("rubric")
        .and_then(|r| r.get("scoring_points"))
        .and_then(Value::as_array)
        .map(|arr| {
            arr.iter()
                .map(|p| RubricPointView {
                    points: s_of(p, "points"),
                    description: s_of(p, "description"),
                })
                .collect()
        })
        .unwrap_or_default();
    let validated = get(v, &["ai_info", "validated"]).and_then(Value::as_bool);
    Some(QuestionView {
        id,
        subject: s_of(v, "subject"),
        question_form: s_of(v, "question_form"),
        difficulty: s_of(v, "difficulty"),
        status: s_of(v, "status"),
        ownership: s_of(v, "ownership"),
        stem_text: sub_str(v, &["stem", "text"]),
        stem_latex: get(v, &["stem", "latex"])
            .and_then(Value::as_array)
            .map(|arr| {
                arr.iter()
                    .filter_map(|x| x.as_str().map(str::to_owned))
                    .collect()
            })
            .unwrap_or_default(),
        stem_figure_refs: get(v, &["stem", "figure_refs"])
            .and_then(Value::as_array)
            .map(|arr| {
                arr.iter()
                    .filter_map(|x| x.as_str().map(str::to_owned))
                    .collect()
            })
            .unwrap_or_default(),
        options,
        answer: s_of(v, "answer"),
        analysis_steps,
        analysis_note: sub_str(v, &["analysis", "note"]),
        rubric_id: sub_str(v, &["rubric", "rubric_id"]),
        rubric_total: s_of(v.get("rubric").unwrap_or(&Value::Null), "total_points"),
        rubric_points,
        knowledge_points: arr_s(v, "knowledge_points"),
        question_types: arr_s(v, "question_types"),
        thinking_methods: arr_s(v, "thinking_methods"),
        sources: arr_s(v, "sources"),
        parent_id: sub_str(v, &["variation", "parent_id"]),
        variation_type: sub_str(v, &["variation", "variation_type"]),
        change_note: sub_str(v, &["variation", "change_note"]),
        ai_generated: sub_bool(v, "generated"),
        ai_model: sub_ai(v, "model"),
        ai_prompt: sub_ai(v, "prompt_version"),
        ai_validated: validated,
        content_hash: s_of(v, "content_hash"),
        version: num_of(v, "version"),
        updated_at: s_of(v, "updated_at"),
        created_at: s_of(v, "created_at"),
    })
}

/// 题型中文名。
pub fn form_zh(f: &str) -> &'static str {
    match f {
        "choice" => "选择",
        "fill_blank" => "填空",
        "solution" => "解答",
        "experiment" => "实验",
        _ => "其他",
    }
}

/// 难度中文名。
pub fn difficulty_zh(d: &str) -> &'static str {
    match d {
        "basic" => "基础",
        "medium" => "中档",
        "gaokao_final" => "高考压轴",
        "qiangji_reference" => "强基参考",
        "extension" => "拓展",
        _ => "未知",
    }
}

/// 归属中文名。
pub fn ownership_zh(o: &str) -> &'static str {
    match o {
        "local" => "本地",
        "personal" => "个人",
        "global" => "总库",
        _ => "未知",
    }
}

/// 变式类型中文名。
pub fn variation_zh(v: &str) -> String {
    match v {
        "original" => "原题".to_owned(),
        "variant_a" => "变式 A".to_owned(),
        "variant_b" => "变式 B".to_owned(),
        "variant_c" => "变式 C".to_owned(),
        "same_type" => "同类型题".to_owned(),
        "same_method_hard" => "同方法难题".to_owned(),
        "" => "—".to_owned(),
        other => other.to_owned(),
    }
}

/// 难度中文名（知识节点枚举）。
pub fn frequency_zh(f: &str) -> &'static str {
    match f {
        "high" => "考频高",
        "medium" => "考频中",
        "low" => "考频低",
        _ => "考频未知",
    }
}

/// 做题流程一步。
#[derive(Clone, Debug, Default, PartialEq)]
pub struct FlowStepView {
    /// 步骤号。
    pub step: u32,
    /// 做什么。
    pub action: String,
    /// 依据。
    pub basis: String,
    /// 易错。
    pub pitfall: String,
}

/// 题型卡视图（`QuestionTypeOut`）。
#[derive(Clone, Debug, Default, PartialEq)]
pub struct QuestionTypeView {
    /// ID。
    pub id: String,
    /// 名称。
    pub name: String,
    /// 学科。
    pub subject: String,
    /// 状态。
    pub status: String,
    /// 版本。
    pub version: u64,
    /// 适用题型。
    pub applicable_forms: Vec<String>,
    /// 知识点。
    pub knowledge_points: Vec<String>,
    /// 思考方式。
    pub thinking_methods: Vec<String>,
    /// 题眼信号。
    pub question_signals: Vec<String>,
    /// 相似点（四项）。
    pub similarity: Vec<(String, String)>,
    /// 共同陷阱。
    pub common_traps: Vec<String>,
    /// 做题流程。
    pub solution_flow: Vec<FlowStepView>,
    /// 常见错误。
    pub common_mistakes: Vec<String>,
    /// 规范要求。
    pub normative_requirements: Vec<String>,
    /// 难度区间下限。
    pub difficulty_min: String,
    /// 难度区间上限。
    pub difficulty_max: String,
    /// 考频。
    pub exam_frequency: String,
    /// 典型例题 ID。
    pub typical_question_ids: Vec<String>,
    /// 出处。
    pub sources: Vec<String>,
    /// AI 生成。
    pub ai_generated: bool,
    /// AI 模型。
    pub ai_model: String,
    /// 提示词版本。
    pub ai_prompt: String,
}

/// 解析 `QuestionTypeOut`。
pub fn parse_question_type(v: &Value) -> Option<QuestionTypeView> {
    let id = s_of(v, "id");
    if id.is_empty() {
        return None;
    }
    let sim = v.get("similarity_points").cloned().unwrap_or(Value::Null);
    let similarity = vec![
        ("题干结构".to_owned(), s_of(&sim, "stem_structure")),
        ("已知 / 设问".to_owned(), s_of(&sim, "known_asked")),
        ("关键条件".to_owned(), s_of(&sim, "key_conditions")),
        ("设问方式".to_owned(), s_of(&sim, "asking_style")),
    ];
    let solution_flow = v
        .get("solution_flow")
        .and_then(Value::as_array)
        .map(|arr| {
            arr.iter()
                .map(|s| FlowStepView {
                    step: num_of(s, "step") as u32,
                    action: s_of(s, "action"),
                    basis: s_of(s, "basis"),
                    pitfall: s_of(s, "pitfall"),
                })
                .collect()
        })
        .unwrap_or_default();
    let pitfalls = v.get("pitfalls_and_norms").cloned().unwrap_or(Value::Null);
    let dr = v.get("difficulty_range").cloned().unwrap_or(Value::Null);
    Some(QuestionTypeView {
        id,
        name: s_of(v, "name"),
        subject: s_of(v, "subject"),
        status: s_of(v, "status"),
        version: num_of(v, "version"),
        applicable_forms: arr_s(v, "applicable_forms"),
        knowledge_points: arr_s(v, "knowledge_points"),
        thinking_methods: arr_s(v, "thinking_methods"),
        question_signals: arr_s(v, "question_signals"),
        similarity,
        common_traps: arr_s(&sim, "common_traps"),
        solution_flow,
        common_mistakes: arr_s(&pitfalls, "common_mistakes"),
        normative_requirements: arr_s(&pitfalls, "normative_requirements"),
        difficulty_min: s_of(&dr, "min"),
        difficulty_max: s_of(&dr, "max"),
        exam_frequency: s_of(v, "exam_frequency"),
        typical_question_ids: arr_s(v, "typical_question_ids"),
        sources: arr_s(v, "sources"),
        ai_generated: sub_bool(v, "generated"),
        ai_model: sub_ai(v, "model"),
        ai_prompt: sub_ai(v, "prompt_version"),
    })
}

// ---------------------------------------------------------------------------
// D-15 任务队列 / D-16 备份
// ---------------------------------------------------------------------------

/// 任务视图（`JobOut`）。
#[derive(Clone, Debug, Default, PartialEq)]
pub struct JobView {
    /// ID。
    pub id: String,
    /// 类型。
    pub job_type: String,
    /// 状态。
    pub status: String,
    /// 已尝试次数。
    pub attempts: u64,
    /// 失败原因（服务端已脱敏截断）。
    pub error: String,
    /// 幂等键。
    pub idempotency_key: String,
    /// 创建时间。
    pub created_at: String,
    /// 更新时间。
    pub updated_at: String,
    /// 开始时间。
    pub started_at: String,
    /// 结束时间。
    pub finished_at: String,
}

/// 解析 `JobOut`。
pub fn parse_job(v: &Value) -> Option<JobView> {
    let id = s_of(v, "id");
    if id.is_empty() {
        return None;
    }
    Some(JobView {
        id,
        job_type: s_of(v, "type"),
        status: s_of(v, "status"),
        attempts: num_of(v, "attempts"),
        error: s_of(v, "error"),
        idempotency_key: s_of(v, "idempotency_key"),
        created_at: s_of(v, "created_at"),
        updated_at: s_of(v, "updated_at"),
        started_at: s_of(v, "started_at"),
        finished_at: s_of(v, "finished_at"),
    })
}

/// 任务状态中文名。
pub fn job_status_zh(s: &str) -> &'static str {
    match s {
        "queued" => "排队",
        "running" => "执行中",
        "done" => "完成",
        "failed" => "失败",
        "cancelled" => "已取消",
        _ => "未知",
    }
}

/// 备份条目视图（`BackupListItem` + 本地校验结果）。
#[derive(Clone, Debug, Default, PartialEq)]
pub struct BackupView {
    /// 备份 ID。
    pub id: String,
    /// 文件名。
    pub filename: String,
    /// 字节数。
    pub size_bytes: u64,
    /// 创建时间。
    pub created_at: String,
    /// 校验结果（None = 未校验；Some(true)=通过；Some(false)=失败）。
    pub valid: Option<bool>,
}

/// 解析 `BackupListItem`。
pub fn parse_backup(v: &Value) -> Option<BackupView> {
    let id = s_of(v, "id");
    if id.is_empty() {
        return None;
    }
    Some(BackupView {
        id,
        filename: s_of(v, "filename"),
        size_bytes: num_of(v, "size_bytes"),
        created_at: s_of(v, "created_at"),
        valid: None,
    })
}

/// 备份大小可读文本。
pub fn size_label(bytes: u64) -> String {
    fmt_bytes(bytes)
}

/// 校验响应解析为 (valid, error_code, message)。
pub fn parse_verify(v: &Value) -> (bool, String, String) {
    (
        bool_of(v, "valid"),
        s_of(v, "error_code"),
        s_of(v, "message"),
    )
}

// ---------------------------------------------------------------------------
// D-17 卷轴工坊
// ---------------------------------------------------------------------------

/// 选题单条目视图。
#[derive(Clone, Debug, Default, PartialEq)]
pub struct SheetItemView {
    /// 题目 ID。
    pub question_id: String,
    /// 顺序（1 起）。
    pub order: u64,
    /// 题型。
    pub form: String,
    /// 难度。
    pub difficulty: String,
    /// 题干摘要。
    pub stem_text: String,
    /// 分值估计。
    pub estimated_score: f64,
}

/// 选题单视图（`SelectionSheetOut` / `SelectionSheetDetailOut`）。
#[derive(Clone, Debug, Default, PartialEq)]
pub struct SheetView {
    /// ID。
    pub id: String,
    /// 标题。
    pub title: String,
    /// 状态（draft / assembled / archived）。
    pub status: String,
    /// 条目数（列表摘要）。
    pub item_count: u64,
    /// 条目（仅详情有）。
    pub items: Vec<SheetItemView>,
}

/// 解析选题单摘要 / 详情。`item_count` 缺省时取 `items.len()`。
pub fn parse_sheet(v: &Value) -> Option<SheetView> {
    let id = s_of(v, "id");
    if id.is_empty() {
        return None;
    }
    let items: Vec<SheetItemView> = v
        .get("items")
        .and_then(Value::as_array)
        .map(|arr| {
            arr.iter()
                .map(|it| {
                    let q = it.get("question").cloned().unwrap_or(Value::Null);
                    SheetItemView {
                        question_id: s_of(it, "question_id"),
                        order: num_of(it, "order"),
                        form: s_of(&q, "question_form"),
                        difficulty: s_of(&q, "difficulty"),
                        stem_text: sub_str(&q, &["stem", "text"]),
                        estimated_score: f_of(&q, "estimated_score"),
                    }
                })
                .collect()
        })
        .unwrap_or_default();
    Some(SheetView {
        id,
        title: s_of(v, "title"),
        status: s_of(v, "status"),
        item_count: if v.get("item_count").is_some() {
            num_of(v, "item_count")
        } else {
            items.len() as u64
        },
        items,
    })
}

/// 选题单状态中文名。
pub fn sheet_status_zh(s: &str) -> &'static str {
    match s {
        "draft" => "草稿",
        "assembled" => "已组卷",
        "archived" => "已归档",
        _ => "草稿",
    }
}

/// 组卷（`assemble`）结果视图。
#[derive(Clone, Debug, Default, PartialEq)]
pub struct AssembleView {
    /// 题量。
    pub question_count: u64,
    /// 总分估计。
    pub estimated_total_score: f64,
    /// 分组摘要（label · count）。
    pub groups: Vec<(String, u32)>,
}

/// 解析 `SelectionAssembleOut`。
pub fn parse_assemble(v: &Value) -> AssembleView {
    let groups = get(v, &["groups", "by_knowledge_point"])
        .and_then(Value::as_array)
        .map(|arr| {
            arr.iter()
                .map(|g| (s_of(g, "label"), num_of(g, "count") as u32))
                .collect()
        })
        .unwrap_or_default();
    AssembleView {
        question_count: num_of(v, "question_count"),
        estimated_total_score: f_of(v, "estimated_total_score"),
        groups,
    }
}

// ---------------------------------------------------------------------------
// D-18 全屏做题区（practice sessions）
// ---------------------------------------------------------------------------

/// 练习会话中的一道题（`PracticeQuestionOut`）。
#[derive(Clone, Debug, Default, PartialEq)]
pub struct ExamQuestionView {
    /// ID。
    pub id: String,
    /// 学科。
    pub subject: String,
    /// 题型。
    pub form: String,
    /// 难度。
    pub difficulty: String,
    /// 题干。
    pub stem_text: String,
    /// 选项。
    pub options: Vec<(String, String)>,
    /// 知识点。
    pub knowledge_points: Vec<String>,
}

/// 一条作答记录（`PracticeAnswerOut`）。
#[derive(Clone, Debug, Default, PartialEq)]
pub struct ExamAnsweredView {
    /// 题目 ID。
    pub question_id: String,
    /// 作答文本（数组 / 对象 / 数字按 JSON 文本）。
    pub answer: String,
    /// 是否自动判对（None = 不自动判分）。
    pub is_correct: Option<bool>,
}

/// 练习会话详情（`PracticeSessionDetailOut`）。
#[derive(Clone, Debug, Default, PartialEq)]
pub struct ExamSessionView {
    /// 会话 ID。
    pub id: String,
    /// 标题。
    pub title: String,
    /// 状态。
    pub status: String,
    /// 题目。
    pub questions: Vec<ExamQuestionView>,
    /// 已提交作答。
    pub answers: Vec<ExamAnsweredView>,
}

fn answer_text(v: &Value) -> String {
    match v {
        Value::String(s) => s.clone(),
        Value::Null => String::new(),
        other => other.to_string(),
    }
}

/// 解析 `PracticeSessionDetailOut`（缺 `id` 返回 None）。
pub fn parse_exam_session(v: &Value) -> Option<ExamSessionView> {
    let id = s_of(v, "id");
    if id.is_empty() {
        return None;
    }
    let questions = v
        .get("questions")
        .and_then(Value::as_array)
        .map(|arr| {
            arr.iter()
                .filter_map(|q| {
                    let qid = s_of(q, "id");
                    if qid.is_empty() {
                        return None;
                    }
                    let options = q
                        .get("options")
                        .and_then(Value::as_array)
                        .map(|o| {
                            o.iter()
                                .map(|x| (s_of(x, "key"), s_of(x, "content")))
                                .collect()
                        })
                        .unwrap_or_default();
                    Some(ExamQuestionView {
                        id: qid,
                        subject: s_of(q, "subject"),
                        form: s_of(q, "question_form"),
                        difficulty: s_of(q, "difficulty"),
                        stem_text: sub_str(q, &["stem", "text"]),
                        options,
                        knowledge_points: arr_s(q, "knowledge_points"),
                    })
                })
                .collect()
        })
        .unwrap_or_default();
    let answers = v
        .get("answers")
        .and_then(Value::as_array)
        .map(|arr| {
            arr.iter()
                .map(|a| ExamAnsweredView {
                    question_id: s_of(a, "question_id"),
                    answer: a.get("answer").map(answer_text).unwrap_or_default(),
                    is_correct: a.get("is_correct").and_then(Value::as_bool),
                })
                .collect()
        })
        .unwrap_or_default();
    Some(ExamSessionView {
        id,
        title: s_of(v, "title"),
        status: s_of(v, "status"),
        questions,
        answers,
    })
}

/// 交卷汇总（`PracticeSummaryOut`）。
#[derive(Clone, Debug, Default, PartialEq)]
pub struct ExamSummaryView {
    /// 总题数。
    pub total: u32,
    /// 已答。
    pub answered: u32,
    /// 对。
    pub correct: u32,
    /// 错。
    pub wrong: u32,
    /// 主观待定。
    pub pending: u32,
    /// 未答。
    pub unanswered: u32,
    /// 得分。
    pub score: f64,
    /// 满分。
    pub max_score: f64,
    /// 用时（秒）。
    pub duration_seconds: u64,
}

/// 解析 `PracticeSummaryOut`。
pub fn parse_exam_summary(v: &Value) -> Option<ExamSummaryView> {
    if v.get("total").is_none() && v.get("session_id").is_none() {
        return None;
    }
    Some(ExamSummaryView {
        total: num_of(v, "total") as u32,
        answered: num_of(v, "answered") as u32,
        correct: num_of(v, "correct") as u32,
        wrong: num_of(v, "wrong") as u32,
        pending: num_of(v, "pending") as u32,
        unanswered: num_of(v, "unanswered") as u32,
        score: f_of(v, "score"),
        max_score: f_of(v, "max_score"),
        duration_seconds: num_of(v, "duration_seconds"),
    })
}

/// 秒数格式化为 `MM:SS`。
pub fn mmss(sec: f32) -> String {
    let s = sec.max(0.0) as u32;
    format!("{:02}:{:02}", s / 60, s % 60)
}

// ---------------------------------------------------------------------------
// D-14 账号管理（admin users）
// ---------------------------------------------------------------------------

/// 账号列表里的一行（`GET /api/v1/admin/users` 的 item）。
#[derive(Clone, Debug, Default, PartialEq, Eq)]
pub struct AdminUserView {
    /// 用户 ID。
    pub id: String,
    /// 登录名。
    pub username: String,
    /// 显示名（可空）。
    pub display_name: String,
    /// 角色（admin / member）。
    pub role: String,
    /// 创建时间。
    pub created_at: String,
    /// 更新时间。
    pub updated_at: String,
}

impl AdminUserView {
    /// 列表里展示的名字：优先显示名，其次登录名。
    pub fn label(&self) -> String {
        if self.display_name.trim().is_empty() {
            self.username.clone()
        } else {
            self.display_name.clone()
        }
    }
}

/// 解析一个账号；缺 `id` 返回 None（`username` 缺失时回退到 `id`）。
pub fn parse_admin_user(v: &Value) -> Option<AdminUserView> {
    let id = s_of(v, "id");
    if id.is_empty() {
        return None;
    }
    let username = s_of(v, "username");
    Some(AdminUserView {
        username: if username.is_empty() {
            id.clone()
        } else {
            username
        },
        id,
        display_name: s_of(v, "display_name"),
        role: s_of(v, "role"),
        created_at: s_of(v, "created_at"),
        updated_at: s_of(v, "updated_at"),
    })
}

/// 解析 `{"items": [...], "total": N}`；缺 `total` 时取 `items.len()`。
#[allow(dead_code)]
pub fn parse_admin_users(v: &Value) -> (Vec<AdminUserView>, u32) {
    let items: Vec<AdminUserView> = v
        .get("items")
        .and_then(Value::as_array)
        .map(|arr| arr.iter().filter_map(parse_admin_user).collect())
        .unwrap_or_default();
    let total = v
        .get("total")
        .and_then(Value::as_u64)
        .map(|n| n.min(u32::MAX as u64) as u32)
        .unwrap_or(items.len().min(u32::MAX as usize) as u32);
    (items, total)
}

// ---------------------------------------------------------------------------
// D-17 打印预览（POST /print/preview 响应）
// ---------------------------------------------------------------------------

/// A4 预览结果视图（`PrintPreviewOut` 中客户端展示所需字段）。
#[derive(Clone, Debug, Default, PartialEq)]
pub struct PrintPreviewView {
    /// 模板 ID。
    pub template_id: String,
    /// 目标（a4 / thermal_58）。
    pub target: String,
    /// 内容类型。
    pub content_type: String,
    /// 字节数。
    pub byte_size: u64,
    /// SHA-256。
    pub sha256: String,
    /// 渲染出的 HTML 原文（可能为空）。
    pub html: String,
    /// 从 HTML 提取的纯文本摘要（最多 160 字）。
    pub text_preview: String,
}

/// 把 HTML 粗提取为纯文本摘要（去标签、压缩空白、截断）。
pub fn html_to_text(html: &str, max_chars: usize) -> String {
    let mut out = String::new();
    let mut in_tag = false;
    for ch in html.chars() {
        match ch {
            '<' => in_tag = true,
            '>' => {
                in_tag = false;
                if !out.ends_with(' ') && !out.is_empty() {
                    out.push(' ');
                }
            }
            _ if !in_tag => {
                if ch.is_whitespace() {
                    if !out.ends_with(' ') && !out.is_empty() {
                        out.push(' ');
                    }
                } else {
                    out.push(ch);
                }
            }
            _ => {}
        }
    }
    let compact: String = out.split_whitespace().collect::<Vec<_>>().join(" ");
    let n = compact.chars().count();
    if n <= max_chars {
        return compact;
    }
    let mut clipped: String = compact.chars().take(max_chars).collect();
    clipped.push('…');
    clipped
}

/// 解析 `POST /print/preview` 响应（缺 `byte_size` 等字段容忍为空）。
pub fn parse_print_preview(v: &Value) -> PrintPreviewView {
    let html = s_of(v, "html");
    PrintPreviewView {
        template_id: s_of(v, "template_id"),
        target: s_of(v, "target"),
        content_type: s_of(v, "content_type"),
        byte_size: num_of(v, "byte_size"),
        sha256: s_of(v, "sha256"),
        text_preview: html_to_text(&html, 160),
        html,
    }
}

#[cfg(test)]
mod tests {
    use super::*;
    use serde_json::json;

    #[test]
    fn parse_source_tolerates_missing_fields() {
        let v = json!({
            "id": "src_1", "name": "自编教材", "level": "A", "source_type": "textbook",
            "status": "approved", "usage_scope": "personal", "version": "2026 版",
            "locator": {"page": "42", "question_no": null, "chapter": "第一章"},
            "entered_by": "u_demo", "ai_info": {"generated": true, "model": "demo"},
            "verification_records": [{"method": "independent_recalculation", "result": "通过", "verified_by": "小光"}]
        });
        let s = parse_source(&v).expect("source");
        assert_eq!(s.id, "src_1");
        assert_eq!(s.loc_page, "42");
        assert_eq!(s.loc_question_no, "");
        assert_eq!(s.loc_chapter, "第一章");
        assert!(s.ai_generated);
        assert_eq!(s.verifications.len(), 1);
        assert!(parse_source(&json!({"name": "无 id"})).is_none());
        assert_eq!(source_type_zh("textbook"), "教材");
        assert_eq!(scope_zh("local_only"), "仅本地");
        assert_eq!(method_zh("independent_recalculation"), "独立验算");
    }

    #[test]
    fn parse_teaching_path_preview_and_applied() {
        let v = json!({
            "id": "tp_1", "name": "物理 · 一阶段样板", "subject": "physics", "stage": "senior",
            "volume_rules": [{"volume": "选必一", "teaching_path": "normal", "note": "一阶段"}],
            "node_overrides": [{"node_id": "kn_a", "teaching_path": "skip", "note": "实验不作要求"}],
            "is_default": true, "status": "draft", "version": 3
        });
        let t = parse_teaching_path(&v, &[("kn_a".to_owned(), "单摆".to_owned())]).unwrap();
        assert_eq!(t.volume_rules.len(), 1);
        assert_eq!(t.node_overrides[0].node_name, "单摆");
        assert_eq!(t.version, 3);
        let pv = parse_preview(&json!({
            "would_change": 1, "unchanged": 1,
            "nodes": [
                {"node_id": "kn_a", "name": "单摆", "from_path": "normal", "to_path": "skip", "to_note": "覆盖 N3", "changed": true},
                {"node_id": "kn_b", "name": "碰撞", "from_path": "normal", "to_path": "normal", "changed": false}
            ]
        }));
        assert_eq!(pv.would_change, 1);
        assert!(pv.nodes[0].changed && pv.nodes[0].basis.contains("覆盖 N3"));
        assert_eq!(pv.nodes[1].basis, "无需变更");
        let ap = parse_applied(&json!({
            "applied": 2, "unchanged": 4, "version": 4,
            "nodes": [
                {"name": "动量", "from_path": "pending", "to_path": "normal", "changed": true},
                {"name": "碰撞", "from_path": "normal", "to_path": "normal", "changed": false}
            ]
        }));
        assert_eq!(ap.applied, 2);
        assert_eq!(ap.nodes.len(), 1);
        assert_eq!(path_zh("pending"), "待补");
    }

    #[test]
    fn parse_knowledge_node_edge_and_question() {
        let n = json!({"id": "kn_1", "name": "动量守恒", "node_type": "knowledge_point", "subject": "physics",
            "stage": "senior", "teaching_path": "normal", "status": "approved", "version": 3,
            "description": {"concept": "系统不受外力", "note": "先选系统"}});
        let kn = parse_knowledge_node(&n).unwrap();
        assert_eq!(kn.note, "先选系统");
        assert_eq!(kn.status, "approved");
        let e = parse_edge(&json!({"id": "ke_1", "from_node_id": "kn_1", "to_node_id": "kn_2", "relation_type": "prerequisite"})).unwrap();
        assert_eq!(relation_zh(&e.relation_type), "前置");
        let q = json!({
            "id": "q_1", "subject": "physics", "question_form": "solution", "difficulty": "medium",
            "status": "approved", "ownership": "personal",
            "stem": {"text": "滑块 A 与弹簧相连", "latex": ["m_1=2"], "figure_refs": []},
            "options": [{"key": "A", "content": "1"}],
            "answer": "v = 1.5 m/s", "analysis": {"steps": [{"index": 1, "content": "动量守恒", "basis": "无外力"}], "note": null},
            "rubric": {"rubric_id": "rb_1", "total_points": 8, "scoring_points": [{"id": "s1", "points": 3, "description": "列式"}]},
            "knowledge_points": ["动量守恒"], "variation": {"parent_id": "q_0", "variation_type": "same_type", "change_note": "改数"},
            "ai_info": {"generated": true, "model": "demo", "validated": true},
            "content_hash": "abc123", "version": 1
        });
        let qv = parse_question(&q).unwrap();
        assert_eq!(qv.stem_text, "滑块 A 与弹簧相连");
        assert_eq!(qv.rubric_points.len(), 1);
        assert_eq!(qv.rubric_total, "8");
        assert_eq!(qv.analysis_steps[0], "动量守恒（依据：无外力）");
        assert_eq!(qv.ai_validated, Some(true));
        assert_eq!(qv.parent_id, "q_0");
        assert_eq!(variation_zh(&qv.variation_type), "同类型题");
        assert!(parse_question(&json!({"stem": {}})).is_none());
    }

    #[test]
    fn parse_question_type_full_seven_sections() {
        let v = json!({
            "id": "qt_1", "name": "碰撞中的动量守恒", "subject": "physics", "status": "approved", "version": 2,
            "applicable_forms": ["solution"], "knowledge_points": ["动量守恒"], "thinking_methods": ["守恒思想"],
            "question_signals": ["时间极短"],
            "similarity_points": {"stem_structure": "两物体", "known_asked": "初末速度", "key_conditions": "合外力为零", "asking_style": "求共速", "common_traps": ["漏判摩擦"]},
            "solution_flow": [{"step": 1, "action": "选系统", "basis": "内力成对", "pitfall": null}],
            "pitfalls_and_norms": {"common_mistakes": ["把内力远大于外力当合外力为零"], "normative_requirements": ["规定正方向"]},
            "difficulty_range": {"min": "basic", "max": "medium"}, "exam_frequency": "high",
            "typical_question_ids": ["q_1", "q_2"], "sources": ["src_1"],
            "ai_info": {"generated": true, "model": "demo", "prompt_version": "qt-v2"}
        });
        let qt = parse_question_type(&v).unwrap();
        assert_eq!(qt.similarity.len(), 4);
        assert_eq!(qt.similarity[0].1, "两物体");
        assert_eq!(qt.common_traps.len(), 1);
        assert_eq!(qt.solution_flow[0].action, "选系统");
        assert_eq!(qt.difficulty_max, "medium");
        assert_eq!(qt.ai_prompt, "qt-v2");
        assert_eq!(qt.typical_question_ids.len(), 2);
    }

    #[test]
    fn parse_job_backup_and_sheet() {
        let j = parse_job(&json!({"id": "job_1", "type": "ingest.recognize", "status": "failed", "attempts": 3, "error": "超时"})).unwrap();
        assert_eq!(j.attempts, 3);
        assert_eq!(job_status_zh(&j.status), "失败");
        let b = parse_backup(&json!({"id": "b1", "filename": "q1.zip", "size_bytes": 13212058, "created_at": "2027-01-01T03:12:00Z"})).unwrap();
        assert_eq!(b.valid, None);
        assert_eq!(size_label(b.size_bytes), "12.6 MiB");
        let (valid, code, _) =
            parse_verify(&json!({"id": "b1", "valid": false, "error_code": "BACKUP_CORRUPT"}));
        assert!(!valid);
        assert_eq!(code, "BACKUP_CORRUPT");
        let s = parse_sheet(&json!({"id": "sh_1", "title": "周末小卷", "status": "draft",
            "items": [{"question_id": "q_1", "order": 1, "question": {"question_form": "choice", "difficulty": "basic", "stem": {"text": "题干"}, "estimated_score": 3}}]})).unwrap();
        assert_eq!(s.item_count, 1);
        assert_eq!(s.items[0].estimated_score, 3.0);
        assert_eq!(s.items[0].stem_text, "题干");
        let a = parse_assemble(&json!({"question_count": 8, "estimated_total_score": 46,
            "groups": {"by_knowledge_point": [{"label": "动量守恒", "count": 3}]}}));
        assert_eq!(a.question_count, 8);
        assert_eq!(a.groups[0], ("动量守恒".to_owned(), 3));
        assert_eq!(sheet_status_zh("assembled"), "已组卷");
    }

    #[test]
    fn parse_exam_session_summary_and_answer_text() {
        let v = json!({
            "id": "ps_1", "title": "热身小练", "status": "active",
            "questions": [{"id": "q_1", "subject": "physics", "question_form": "choice", "difficulty": "basic",
                "stem": {"text": "小球撞墙"}, "options": [{"key": "A", "content": "-7 kg·m/s"}], "knowledge_points": ["动量"]}],
            "answers": [{"question_id": "q_1", "answer": "A", "is_correct": true}]
        });
        let s = parse_exam_session(&v).unwrap();
        assert_eq!(s.questions.len(), 1);
        assert_eq!(s.questions[0].options[0].0, "A");
        assert_eq!(s.answers[0].is_correct, Some(true));
        assert!(parse_exam_session(&json!({"title": "无 id"})).is_none());
        let sm = parse_exam_summary(&json!({"total": 5, "answered": 4, "correct": 3, "wrong": 1, "pending": 0, "unanswered": 1, "score": 3.0, "max_score": 5.0, "duration_seconds": 192})).unwrap();
        assert_eq!(sm.correct, 3);
        assert_eq!(sm.unanswered, 1);
        assert!(parse_exam_summary(&json!({"foo": 1})).is_none());
        assert_eq!(answer_text(&json!("A")), "A");
        assert_eq!(answer_text(&json!([1, 2])), "[1,2]");
        assert_eq!(mmss(522.0), "08:42");
        assert_eq!(mmss(-3.0), "00:00");
    }

    #[test]
    fn parse_admin_users_and_print_preview() {
        let (users, total) = parse_admin_users(&json!({
            "items": [
                {"id": "u_1", "username": "demo_admin", "display_name": "阿星", "role": "admin",
                 "created_at": "2027-01-01T00:00:00Z", "updated_at": "2027-01-01T00:00:00Z"},
                {"id": "u_2", "username": "demo_member", "display_name": null, "role": "member"},
                {"username": "no_id", "role": "member"}
            ],
            "total": 5
        }));
        assert_eq!(users.len(), 2, "缺 id 的项被跳过");
        assert_eq!(total, 5);
        assert_eq!(users[0].label(), "阿星");
        assert_eq!(users[0].role, "admin");
        assert_eq!(users[1].display_name, "");
        assert_eq!(users[1].label(), "demo_member");
        // 缺 total 回退到 items 数
        let (items, total) = parse_admin_users(&json!({"items": [{"id": "u_9", "username": "x"}]}));
        assert_eq!(items.len(), 1);
        assert_eq!(total, 1);
        let (empty, total0) = parse_admin_users(&json!({"items": []}));
        assert!(empty.is_empty());
        assert_eq!(total0, 0);
        // A4 预览解析与 HTML 文本摘要
        let pv = parse_print_preview(&json!({
            "template_id": "a4_sheet", "target": "a4", "content_type": "text/html; charset=utf-8",
            "byte_size": 2048, "sha256": "abcdef0123456789",
            "html": "<html><body><h1>动量守恒 · 周末小卷</h1><p>1. 滑块 A 与弹簧相连</p></body></html>"
        }));
        assert_eq!(pv.template_id, "a4_sheet");
        assert_eq!(pv.byte_size, 2048);
        assert!(pv.text_preview.contains("动量守恒 · 周末小卷"));
        assert!(pv.text_preview.contains("滑块 A"));
        assert!(!pv.text_preview.contains('<'));
        assert_eq!(html_to_text("<b>a</b>  <i>b</i>", 10), "a b");
        assert_eq!(html_to_text("<p>1234567890</p>", 4), "1234…");
        // 题目解析带 figure_refs，供 PATCH stem 原样带回
        let q = parse_question(&json!({
            "id": "q_1", "stem": {"text": "题干", "latex": ["v=at"], "figure_refs": ["fig_1", "fig_2"]}
        }))
        .unwrap();
        assert_eq!(
            q.stem_figure_refs,
            vec!["fig_1".to_owned(), "fig_2".to_owned()]
        );
    }
}
