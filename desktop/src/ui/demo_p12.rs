//! P1/P2 电脑页演示数据（全部自编虚构、物理自洽；不含真实教辅、题库或用户数据）。
//!
//! 未连接服务端时各页用这里的演示数据；已连接时用 `views::parse_*` 解析的真实数据，
//! 两者结构相同，页面只画一份。

use crate::ui::views::*;

/// D-09 演示出处（第 2 条 `src_demo02` 为待审：不可选「总库」）。
pub fn sources() -> Vec<SourceView> {
    vec![
        SourceView {
            id: "src_demo01".into(),
            name: "自编课程标准摘录（虚构）".into(),
            level: "A".into(),
            source_type: "curriculum_standard".into(),
            status: "approved".into(),
            usage_scope: "personal".into(),
            version: "自编示例 · 2026".into(),
            loc_page: "18".into(),
            loc_chapter: "课标 · 页码 18".into(),
            entered_by: "阿星（虚构）".into(),
            reviewed_by: "老周（虚构）".into(),
            license_note: "自编示例，仅用于版式演示".into(),
            verifications: vec![
                VerificationView {
                    method: "cross_source_agreement".into(),
                    result: "通过".into(),
                    verified_by: "老周（虚构）".into(),
                    verified_at: "2026-12-29 21:10".into(),
                    note: "与教材目录一致".into(),
                },
                VerificationView {
                    method: "manual_review".into(),
                    result: "通过".into(),
                    verified_by: "小光（虚构）".into(),
                    verified_at: "2026-12-29 21:40".into(),
                    note: String::new(),
                },
            ],
            updated_at: "2026-12-30T03:12:00Z".into(),
            ..Default::default()
        },
        SourceView {
            id: "src_demo02".into(),
            name: "自编教材 · 物理 选择性必修第一册（虚构）".into(),
            level: "B".into(),
            source_type: "textbook".into(),
            status: "pending_review".into(),
            usage_scope: "personal".into(),
            version: "自编示例 · 2026 版".into(),
            loc_page: "42".into(),
            loc_question_no: String::new(),
            loc_chapter: "第一章 动量".into(),
            loc_section: "第 3 节".into(),
            loc_clause: String::new(),
            loc_note: "自编示例".into(),
            entered_by: "阿星（虚构）".into(),
            license_note: "自编示例，仅用于版式演示".into(),
            verifications: vec![
                VerificationView {
                    method: "independent_recalculation".into(),
                    result: "通过".into(),
                    verified_by: "小光（虚构）".into(),
                    verified_at: "2026-12-30 21:14".into(),
                    note: "独立推导 m₁v₁+m₂v₂=m₁v₁′+m₂v₂′，与摘录一致".into(),
                },
                VerificationView {
                    method: "textbook_cross_check".into(),
                    result: "通过".into(),
                    verified_by: "阿星（虚构）".into(),
                    verified_at: "2026-12-30 21:20".into(),
                    note: "章节 / 小节定位与摘录一致（自编示例）".into(),
                },
            ],
            updated_at: "2026-12-30T13:20:00Z".into(),
            ..Default::default()
        },
        SourceView {
            id: "src_demo03".into(),
            name: "自编教辅 · 动量专题（虚构）".into(),
            level: "B".into(),
            source_type: "study_guide".into(),
            status: "approved".into(),
            usage_scope: "global".into(),
            version: "自编示例".into(),
            loc_page: "36".into(),
            loc_question_no: "题号 4".into(),
            loc_chapter: "动量专题".into(),
            entered_by: "小光（虚构）".into(),
            reviewed_by: "阿星（虚构）".into(),
            license_note: "自建示例内容，可公开".into(),
            updated_at: "2026-12-30T02:00:00Z".into(),
            ..Default::default()
        },
        SourceView {
            id: "src_demo04".into(),
            name: "自编科普「动量守恒」（虚构）".into(),
            level: "C".into(),
            source_type: "web".into(),
            status: "draft".into(),
            usage_scope: "local_only".into(),
            loc_chapter: "第三章 · 碰撞".into(),
            loc_note: "仅作线索".into(),
            entered_by: "阿澈（虚构）".into(),
            license_note: "网络来源仅线索，不作依据".into(),
            updated_at: "2026-12-29T08:00:00Z".into(),
            ..Default::default()
        },
        SourceView {
            id: "src_demo05".into(),
            name: "自编模拟卷 · 第 4 题（虚构）".into(),
            level: "A".into(),
            source_type: "gaokao_real".into(),
            status: "approved".into(),
            usage_scope: "global".into(),
            version: "自编示例".into(),
            loc_question_no: "题号 4".into(),
            entered_by: "老周（虚构）".into(),
            reviewed_by: "阿星（虚构）".into(),
            license_note: "自编模拟题，可公开".into(),
            updated_at: "2026-12-28T10:00:00Z".into(),
            ..Default::default()
        },
        SourceView {
            id: "src_demo06".into(),
            name: "自编手记 · 动量守恒怎么用（虚构）".into(),
            level: "B".into(),
            source_type: "self_authored".into(),
            status: "approved".into(),
            usage_scope: "personal".into(),
            loc_note: "个人推导手记".into(),
            entered_by: "阿星（虚构）".into(),
            license_note: "个人自编笔记".into(),
            updated_at: "2026-12-27T12:00:00Z".into(),
            ..Default::default()
        },
    ]
}

/// D-10 演示教学路径配置：物理（v3，含 4 条册次规则 + 3 条节点覆盖）与数学（v1）。
pub fn teaching_paths() -> Vec<TeachingPathView> {
    vec![
        TeachingPathView {
            id: "tp_demo01".into(),
            name: "物理 · 一阶段样板".into(),
            subject: "physics".into(),
            stage: "senior".into(),
            description: "一阶段样板：选必一第一章、第二章为正常教学，必修三按学校安排跳过".into(),
            volume_rules: vec![
                VolumeRuleView {
                    volume: "必修三".into(),
                    path: "skip".into(),
                    note: "学校跳过；前置待补".into(),
                },
                VolumeRuleView {
                    volume: "必修三".into(),
                    path: "skip".into(),
                    note: "重复规则".into(),
                },
                VolumeRuleView {
                    volume: "选必二".into(),
                    path: "pending".into(),
                    note: "需先补修必修三".into(),
                },
                VolumeRuleView {
                    volume: "选必一".into(),
                    path: "normal".into(),
                    note: "一阶段样板".into(),
                },
            ],
            node_overrides: vec![
                OverrideView {
                    node_id: "kn_demo06".into(),
                    node_name: "带电粒子在电场中的加速".into(),
                    path: "normal".into(),
                    note: "覆盖 必修三 skip → normal（先补）".into(),
                },
                OverrideView {
                    node_id: "kn_override_2".into(),
                    node_name: "反冲".into(),
                    path: "pending".into(),
                    note: "覆盖 选必一 normal → pending（拓展）".into(),
                },
                OverrideView {
                    node_id: "kn_demo07".into(),
                    node_name: "单摆".into(),
                    path: "skip".into(),
                    note: "覆盖 选必一 normal → skip（实验不作要求）".into(),
                },
            ],
            is_default: true,
            status: "draft".into(),
            version: 3,
            updated_at: "2026-12-30T13:40:00Z".into(),
        },
        TeachingPathView {
            id: "tp_demo02".into(),
            name: "数学 · 平面向量".into(),
            subject: "math".into(),
            stage: "senior".into(),
            description: "数学平面向量（自编示例）".into(),
            volume_rules: vec![VolumeRuleView {
                volume: "必修二".into(),
                path: "normal".into(),
                note: "平面向量".into(),
            }],
            status: "draft".into(),
            version: 1,
            updated_at: "2026-12-29T09:00:00Z".into(),
            ..Default::default()
        },
    ]
}

/// D-10 演示本地预览（`apply-preview` 的代表态）。
pub fn preview() -> PreviewView {
    PreviewView {
        would_change: 3,
        unchanged: 3,
        nodes: vec![
            PreviewNodeView {
                node_id: "kn_demo02".into(),
                name: "动量定理".into(),
                from_path: "pending".into(),
                to_path: "normal".into(),
                changed: true,
                basis: "册次规则 R1".into(),
            },
            PreviewNodeView {
                node_id: "kn_demo04".into(),
                name: "碰撞".into(),
                from_path: "normal".into(),
                to_path: "normal".into(),
                changed: false,
                basis: "册次规则 R1".into(),
            },
            PreviewNodeView {
                node_id: "kn_override_2".into(),
                name: "反冲".into(),
                from_path: "normal".into(),
                to_path: "pending".into(),
                changed: true,
                basis: "节点覆盖 N2（优先）".into(),
            },
            PreviewNodeView {
                node_id: "kn_demo06".into(),
                name: "带电粒子在电场中的加速".into(),
                from_path: "skip".into(),
                to_path: "normal".into(),
                changed: true,
                basis: "节点覆盖 N1（优先）".into(),
            },
            PreviewNodeView {
                node_id: "kn_demo07".into(),
                name: "单摆".into(),
                from_path: "skip".into(),
                to_path: "skip".into(),
                changed: false,
                basis: "节点覆盖 N3（优先）".into(),
            },
            PreviewNodeView {
                node_id: "kn_demo09".into(),
                name: "弹簧振子".into(),
                from_path: "normal".into(),
                to_path: "normal".into(),
                changed: false,
                basis: "册次规则 R1".into(),
            },
        ],
    }
}

/// D-10 演示 apply 结果（3 变更 / 3 不变）。
pub fn applied() -> AppliedView {
    AppliedView {
        applied: 3,
        unchanged: 3,
        version: 4,
        nodes: vec![
            ("动量定理".into(), "pending".into(), "normal".into()),
            ("反冲".into(), "normal".into(), "pending".into()),
            (
                "带电粒子在电场中的加速".into(),
                "skip".into(),
                "normal".into(),
            ),
        ],
    }
}

/// D-11 演示知识节点（9 条；选中第 3 条 `kn_demo03` 动量守恒）。
pub fn knowledge_nodes() -> Vec<KnowledgeNodeView> {
    let mk = |id: &str, name: &str, ty: &str, path: &str, status: &str, ver: u64, note: &str| {
        KnowledgeNodeView {
            id: id.into(),
            name: name.into(),
            node_type: ty.into(),
            subject: "physics".into(),
            stage: "senior".into(),
            teaching_path: path.into(),
            status: status.into(),
            version: ver,
            note: note.into(),
            updated_at: "2026-12-30T12:00:00Z".into(),
            ..Default::default()
        }
    };
    vec![
        mk(
            "kn_demo01",
            "第一章 动量守恒定律",
            "chapter",
            "normal",
            "approved",
            2,
            "章节点",
        ),
        mk(
            "kn_demo02",
            "动量定理",
            "knowledge_point",
            "normal",
            "approved",
            3,
            "合外力的冲量等于动量变化量。",
        ),
        mk(
            "kn_demo03",
            "动量守恒",
            "knowledge_point",
            "normal",
            "approved",
            3,
            "系统不受外力或所受外力之和为零时，总动量保持不变。先选系统，再判受力。",
        ),
        mk(
            "kn_demo04",
            "碰撞",
            "knowledge_point",
            "normal",
            "approved",
            2,
            "弹性碰撞 / 非弹性碰撞。",
        ),
        mk(
            "kn_demo05",
            "反冲",
            "knowledge_point",
            "normal",
            "approved",
            1,
            "系统内部分离，动量反向。",
        ),
        mk(
            "kn_demo06",
            "带电粒子在电场中的加速",
            "knowledge_point",
            "skip",
            "approved",
            2,
            "动能定理。",
        ),
        mk(
            "kn_demo07",
            "单摆",
            "knowledge_point",
            "skip",
            "approved",
            1,
            "简谐运动。",
        ),
        mk(
            "kn_demo08",
            "机械能守恒",
            "knowledge_point",
            "normal",
            "approved_with_changes",
            4,
            "只有重力或弹力做功。",
        ),
        mk(
            "kn_demo09",
            "弹簧振子",
            "knowledge_point",
            "pending",
            "pending_review",
            1,
            "回复力 F = -kx。",
        ),
    ]
}

/// D-11 演示知识关系（8 条；`kn_demo05` 反冲 3 条用于级联删除演示）。
pub fn knowledge_edges() -> Vec<EdgeView> {
    let e = |id: &str, from: &str, to: &str, ty: &str| EdgeView {
        id: id.into(),
        from: from.into(),
        to: to.into(),
        relation_type: ty.into(),
        description: String::new(),
    };
    vec![
        e("ke_demo01", "kn_demo02", "kn_demo03", "prerequisite"),
        e("ke_demo02", "kn_demo03", "kn_demo04", "prerequisite"),
        e("ke_demo03", "kn_demo03", "kn_demo05", "prerequisite"),
        e("ke_demo04", "kn_demo01", "kn_demo03", "contains"),
        e("ke_demo05", "kn_demo03", "kn_demo08", "method_related"),
        e("ke_demo06", "kn_demo05", "kn_demo03", "method_related"),
        e("ke_demo07", "kn_demo05", "kn_demo09", "easily_confused"),
        e("ke_demo08", "kn_demo04", "kn_demo08", "prerequisite"),
    ]
}

fn rubric(points: &[(&str, &str)]) -> Vec<RubricPointView> {
    points
        .iter()
        .map(|(p, d)| RubricPointView {
            points: (*p).to_owned(),
            description: (*d).to_owned(),
        })
        .collect()
}

/// D-12 演示题目（7 条；选中第 5 条 `q_demo05`）。
pub fn questions() -> Vec<QuestionView> {
    let base = |id: &str, form: &str, diff: &str, status: &str, stem: &str| QuestionView {
        id: id.into(),
        subject: "physics".into(),
        question_form: form.into(),
        difficulty: diff.into(),
        status: status.into(),
        ownership: "personal".into(),
        stem_text: stem.into(),
        updated_at: "2026-12-30T13:00:00Z".into(),
        created_at: "2026-12-30T08:00:00Z".into(),
        ..Default::default()
    };
    vec![
        QuestionView {
            stem_text: "光滑水平面上，A 球以 4 m/s 与静止 B 球正碰后共速。求 B 的质量范围。（自编示例）".into(),
            answer: "m_B ≥ 1 kg（自编示例答案）".into(),
            knowledge_points: vec!["动量守恒".into()],
            analysis_steps: vec!["碰撞过程动量守恒：m_A v_0 = (m_A + m_B) v".into()],
            content_hash: "sha256:7f3a…c12e".into(),
            version: 1,
            ..base("q_demo01", "choice", "basic", "approved", "")
        },
        QuestionView {
            stem_text: "质量 1 kg 的小球以 4 m/s 撞墙、反弹 3 m/s，求动量变化量。（自编示例）".into(),
            answer: "−7 kg·m/s（取初速度方向为正）".into(),
            knowledge_points: vec!["动量定理".into()],
            analysis_steps: vec!["取向右为正：p₀ = +4 kg·m/s，p = −3 kg·m/s，Δp = p − p₀ = −7 kg·m/s".into()],
            content_hash: "sha256:1b2c…9e0f".into(),
            version: 1,
            ..base("q_demo02", "choice", "basic", "approved", "")
        },
        QuestionView {
            stem_text: "滑块 A 与弹簧相连，B 静止。求共同速度与最大弹性势能。（自编示例，父题）".into(),
            answer: "v = 1.5 m/s；E_p = 4.5 J（m₁ = m₂ = 2 kg，v₀ = 3 m/s）".into(),
            knowledge_points: vec!["动量守恒".into(), "机械能守恒".into()],
            analysis_steps: vec![
                "水平方向不受外力：m₁v₀ = (m₁+m₂)v → v = 1.5 m/s".into(),
                "能量守恒：E_p = ½m₁v₀² − ½(m₁+m₂)v² = 9 − 4.5 = 4.5 J".into(),
            ],
            question_types: vec!["qt_demo01".into()],
            content_hash: "sha256:a1b2…c3d4".into(),
            version: 2,
            ..base("q_demo03", "solution", "medium", "approved", "")
        },
        QuestionView {
            stem_text: "两滑块夹弹簧，求弹簧最短时的共同速度与最大弹性势能。（自编示例，同类型题）".into(),
            answer: "v = 1.5 m/s；E_p = 4.5 J".into(),
            knowledge_points: vec!["动量守恒".into(), "机械能守恒".into()],
            parent_id: "q_demo03".into(),
            variation_type: "same_type".into(),
            change_note: "设问改为求弹簧最短时的共同速度".into(),
            content_hash: "sha256:d4e5…f6a7".into(),
            version: 1,
            ..base("q_demo04", "solution", "medium", "approved", "")
        },
        QuestionView {
            stem_text: "滑块 A（m₁=2 kg）以 v₀=3 m/s 向右运动，与静止的滑块 B（m₂=2 kg）通过轻弹簧相连。求弹簧压缩到最短时两滑块的共同速度大小与弹簧的最大弹性势能。（自编示例）".into(),
            answer: "(1) v = 1.5 m/s   (2) E_p = 4.5 J".into(),
            knowledge_points: vec!["动量守恒".into(), "机械能守恒".into()],
            thinking_methods: vec!["守恒思想".into()],
            analysis_steps: vec![
                "水平方向系统不受外力，动量守恒：m₁v₀ = (m₁+m₂)v → v = 1.5 m/s".into(),
                "弹簧最短时两滑块共速，由能量守恒：E_p = ½m₁v₀² − ½(m₁+m₂)v² = 9 − 4.5 = 4.5 J".into(),
            ],
            rubric_id: "rb_demo02".into(),
            rubric_total: "8".into(),
            rubric_points: rubric(&[
                ("2", "选系统并说明水平方向合外力为零"),
                ("2", "列动量守恒式 m₁v₀ = (m₁+m₂)v 并求出 v = 1.5 m/s"),
                ("2", "说明弹簧最短时两滑块共速"),
                ("2", "列能量守恒式求出 E_p = 4.5 J"),
            ]),
            question_types: vec!["qt_demo01".into()],
            sources: vec!["src_demo05".into()],
            parent_id: "q_demo03".into(),
            variation_type: "same_type".into(),
            change_note: "m₂ 由 1 kg 改为 2 kg，设问改为求最大弹性势能".into(),
            ai_generated: true,
            ai_model: "本地规则引擎（演示）".into(),
            ai_prompt: "variant-v1".into(),
            ai_validated: Some(true),
            content_hash: "sha256:9f3a…c21e".into(),
            version: 1,
            ..base("q_demo05", "solution", "medium", "approved", "")
        },
        QuestionView {
            stem_text: "反冲：火箭喷气后箭体速度。（自编示例，草稿）".into(),
            answer: "v = 8 m/s（自编示例）".into(),
            knowledge_points: vec!["反冲".into()],
            content_hash: "sha256:5566…7788".into(),
            version: 1,
            ..base("q_demo06", "fill_blank", "basic", "draft", "")
        },
        QuestionView {
            stem_text: "变式：弹簧最大弹性势能（拓展设问）。（自编示例，待审）".into(),
            answer: "E_p = 4.5 J".into(),
            knowledge_points: vec!["动量守恒".into(), "机械能守恒".into()],
            question_types: vec!["qt_demo01".into()],
            parent_id: "q_demo03".into(),
            variation_type: "same_method_hard".into(),
            change_note: "拓展设问".into(),
            content_hash: "sha256:2233…4455".into(),
            version: 1,
            ..base("q_demo07", "solution", "gaokao_final", "pending_review", "")
        },
    ]
}

/// D-13 演示题型卡（6 张；第 1 张为选中代表态）。
pub fn question_types() -> Vec<QuestionTypeView> {
    let mk =
        |n: u32, name: &str, status: &str, knowledge: &[&str], method: &[&str]| QuestionTypeView {
            id: format!("qt_demo{n:02}"),
            name: name.into(),
            subject: "physics".into(),
            status: status.into(),
            version: 2,
            knowledge_points: knowledge.iter().map(|s| (*s).into()).collect(),
            thinking_methods: method.iter().map(|s| (*s).into()).collect(),
            difficulty_min: "medium".into(),
            difficulty_max: "medium".into(),
            exam_frequency: "medium".into(),
            ai_generated: true,
            ai_model: "AI 归纳（演示）".into(),
            ai_prompt: "qt-v2".into(),
            ..Default::default()
        };
    let mut first = mk(
        1,
        "碰撞中的动量守恒",
        "approved",
        &["动量守恒"],
        &["守恒思想", "模型建构"],
    );
    first.applicable_forms = vec!["solution".into(), "choice".into()];
    first.question_signals = vec![
        "两物体作用时间极短".into(),
        "只给初末速度、求共同速度".into(),
        "出现「碰撞」「爆炸」「反冲」「恰好不相撞」".into(),
    ];
    first.similarity = vec![
        (
            "题干结构".into(),
            "两物体、作用时间极短，给初末状态或求共同速度".into(),
        ),
        ("已知 / 设问".into(), "只比较初、末两个状态".into()),
        (
            "关键条件".into(),
            "系统合外力为零（或内力远大于外力）".into(),
        ),
        ("设问方式".into(), "求速度、求损失、判断能否发生".into()),
    ];
    first.common_traps = vec!["漏判地面摩擦".into(), "不先规定正方向".into()];
    first.solution_flow = vec![
        FlowStepView {
            step: 1,
            action: "选系统".into(),
            basis: "把发生作用的物体看成一个系统".into(),
            pitfall: "内力成对出现，不改变系统总动量".into(),
        },
        FlowStepView {
            step: 2,
            action: "判外力、定正向".into(),
            basis: "检查合外力是否为零（或内力远大于外力）".into(),
            pitfall: "规定正方向，速度带符号".into(),
        },
        FlowStepView {
            step: 3,
            action: "列式代入".into(),
            basis: "m₁v₁ + m₂v₂ = m₁v₁′ + m₂v₂′".into(),
            pitfall: "结果回到实际方向".into(),
        },
    ];
    first.common_mistakes = vec![
        "把「内力远大于外力」当成「合外力为零」".into(),
        "不规定正方向，速度不带符号".into(),
        "只写数值不写单位与方向".into(),
        "不说明「碰撞时间极短」的近似条件".into(),
    ];
    first.normative_requirements = vec!["先规定正方向".into(), "写单位与方向".into()];
    first.exam_frequency = "high".into();
    first.difficulty_min = "basic".into();
    first.difficulty_max = "medium".into();
    first.typical_question_ids = vec!["q_demo01".into(), "q_demo03".into(), "q_demo05".into()];
    first.sources = vec!["src_demo02".into()];
    first.ai_generated = true;
    first.version = 2;
    vec![
        first,
        mk(
            2,
            "爆炸与反冲模型",
            "approved",
            &["动量守恒"],
            &["守恒思想", "模型建构"],
        ),
        mk(
            3,
            "轻绳连接体的机械能守恒",
            "approved",
            &["机械能守恒"],
            &["模型建构"],
        ),
        mk(4, "单摆周期与图像", "approved", &["简谐运动"], &["图像法"]),
        mk(
            5,
            "碰撞后共速的动能损失",
            "draft",
            &["动量守恒"],
            &["能量观点"],
        ),
        mk(
            6,
            "弹簧振子的能量",
            "pending_review",
            &["简谐运动"],
            &["能量观点"],
        ),
    ]
}

/// D-15 演示任务（7 条、5 状态；选中第 4 条 `job_demo04`）。
pub fn jobs() -> Vec<JobView> {
    let mk =
        |id: &str, ty: &str, status: &str, attempts: u64, key: &str, updated: &str, err: &str| {
            JobView {
                id: id.into(),
                job_type: ty.into(),
                status: status.into(),
                attempts,
                error: err.into(),
                idempotency_key: key.into(),
                created_at: "2027-01-01T14:20:00Z".into(),
                updated_at: updated.into(),
                ..Default::default()
            }
        };
    vec![
        mk(
            "job_demo01",
            "ingest.recognize",
            "queued",
            0,
            "batch_demo01:page_03",
            "2027-01-01T14:51:02Z",
            "",
        ),
        mk(
            "job_demo02",
            "ingest.recognize",
            "running",
            1,
            "batch_demo01:page_04",
            "2027-01-01T14:50:41Z",
            "",
        ),
        mk(
            "job_demo03",
            "print.render",
            "done",
            1,
            "sheet_demo01:v1",
            "2027-01-01T14:47:10Z",
            "",
        ),
        mk(
            "job_demo04",
            "ingest.recognize",
            "failed",
            3,
            "batch_demo01:page_02",
            "2027-01-01T14:44:36Z",
            "识别服务返回 504：页面批处理超时；第 3 次尝试仍失败，任务置 failed。已自动重试 2 次（退避 2s → 4s）。",
        ),
        mk(
            "job_demo05",
            "grading.finalize",
            "failed",
            3,
            "grade_demo02",
            "2027-01-01T14:41:05Z",
            "批阅定稿依赖的评分细则读取超时；已达最大尝试次数。",
        ),
        mk(
            "job_demo06",
            "print.render",
            "cancelled",
            1,
            "sheet_demo02:v1",
            "2027-01-01T14:39:22Z",
            "",
        ),
        mk(
            "job_demo07",
            "grading.finalize",
            "done",
            1,
            "grade_demo01",
            "2027-01-01T14:35:50Z",
            "",
        ),
    ]
}

/// D-16 演示备份（5 条；第 3 条未校验、第 5 条校验失败）。
pub fn backups() -> Vec<BackupView> {
    let mk = |id: &str, name: &str, size: u64, created: &str, valid: Option<bool>| BackupView {
        id: id.into(),
        filename: name.into(),
        size_bytes: size,
        created_at: created.into(),
        valid,
    };
    vec![
        mk(
            "bk_demo01",
            "q1-backup-20270101-031200.zip",
            13_212_058,
            "2027-01-01T03:12:00Z",
            Some(true),
        ),
        mk(
            "bk_demo02",
            "q1-backup-20261231-031200.zip",
            13_002_342,
            "2026-12-31T03:12:00Z",
            Some(true),
        ),
        mk(
            "bk_demo03",
            "q1-backup-20261230-214005.zip",
            12_477_645,
            "2026-12-30T21:40:05Z",
            None,
        ),
        mk(
            "bk_demo04",
            "q1-backup-20261230-031200.zip",
            12_372_889,
            "2026-12-30T03:12:00Z",
            Some(true),
        ),
        mk(
            "bk_demo05",
            "q1-backup-20261229-031200.zip",
            12_268_001,
            "2026-12-29T03:12:00Z",
            Some(false),
        ),
    ]
}

/// D-17 演示选题单（`sheet_demo01` 8 题，选中）。
pub fn sheets() -> Vec<SheetView> {
    let items = [
        (
            "q_demo01",
            1,
            "choice",
            "basic",
            "动量变化量（矢量方向）",
            3.0,
        ),
        ("q_demo02", 2, "choice", "basic", "碰撞中的动量守恒", 3.0),
        (
            "q_demo03",
            3,
            "experiment",
            "medium",
            "验证动量守恒（气垫导轨）",
            6.0,
        ),
        (
            "q_demo04",
            4,
            "solution",
            "medium",
            "滑块与弹簧（原错题）",
            8.0,
        ),
        ("q_demo05", 5, "solution", "medium", "碰撞与能量损失", 8.0),
        (
            "q_demo06",
            6,
            "solution",
            "medium",
            "板块模型中的相对位移",
            6.0,
        ),
        ("q_demo07", 7, "solution", "medium", "反冲：火箭的速度", 6.0),
        (
            "q_demo08",
            8,
            "solution",
            "extension",
            "压轴选做：多次碰撞",
            6.0,
        ),
    ];
    let items: Vec<SheetItemView> = items
        .iter()
        .map(|(q, order, form, diff, stem, score)| SheetItemView {
            question_id: (*q).into(),
            order: *order,
            form: (*form).into(),
            difficulty: (*diff).into(),
            stem_text: (*stem).into(),
            estimated_score: *score,
        })
        .collect();
    vec![SheetView {
        id: "sheet_demo01".into(),
        title: "动量守恒 · 周末小卷".into(),
        status: "draft".into(),
        item_count: 8,
        items,
    }]
}

/// D-17 四阶矩阵的一格（演示）。
#[derive(Clone, Copy)]
pub struct MatrixCell {
    /// 状态文字：沿用原题 / 已生成 / 校验未过 / 生成失败 / 生成中 / 未生成。
    pub status: &'static str,
    /// 五项校验通过数（0..5）。
    pub passed: u8,
    /// 五项校验逐项：答案验算 / 唯一性 / LaTeX / 去重 / 超纲。
    pub checks: [bool; 5],
    /// 是否可选。
    pub selectable: bool,
    /// 默认是否已选。
    pub selected: bool,
    /// 备注（改动说明 / 未过项）。
    pub note: &'static str,
    /// 抽屉里的题目草案。
    pub draft: &'static str,
}

/// 四阶矩阵的行（3 道错题）。
pub const MATRIX_ROWS: [(&str, &str, &str); 3] = [
    ("滑块—弹簧模型", "q_demo03", "错因 漏判摩擦"),
    ("碰撞后共速的动能损失", "q_demo08", "错因 动能方向"),
    ("板块模型中的相对位移", "q_demo09", "错因 相对位移"),
];

/// 四阶名称。
pub const MATRIX_STAGES: [&str; 4] = [
    "一阶 原题重现",
    "二阶 改题试炼",
    "三阶 同类挑战",
    "四阶 强基 · 清北参考",
];

const ALL_PASS: [bool; 5] = [true, true, true, true, true];
const FOUR_PASS: [bool; 5] = [true, false, true, true, true];
const THREE_PASS: [bool; 5] = [true, true, false, true, false];

/// 四阶重做矩阵（自编演示数据；服务端未实现四阶生成与五项校验 → 概念扩展）。
#[rustfmt::skip]
pub const MATRIX: [[MatrixCell; 4]; 3] = [
    [
        MatrixCell { status: "沿用原题", passed: 5, checks: ALL_PASS, selectable: true, selected: true, note: "一阶原题，不改数据", draft: "滑块 A 与弹簧相连，B 静止。求共同速度与最大弹性势能。" },
        MatrixCell { status: "已生成", passed: 5, checks: ALL_PASS, selectable: true, selected: true, note: "m₂ 1→2 kg；设问改求 E_p,max", draft: "滑块 A（m₁ = 2 kg）以 v₀ = 3 m/s 向右运动，与静止的滑块 B（m₂ = 2 kg）通过轻弹簧相连。求弹簧压缩到最短时两滑块的共同速度大小与弹簧的最大弹性势能。\n答案：v = 1.5 m/s；E_p = 4.5 J · 来源：q_demo03 · variation_type = same_type" },
        MatrixCell { status: "校验未过", passed: 4, checks: FOUR_PASS, selectable: false, selected: false, note: "唯一性：选项 B 与 C 等价", draft: "（校验未过，不可勾选）" },
        MatrixCell { status: "已生成", passed: 5, checks: ALL_PASS, selectable: true, selected: true, note: "AI 生成 · 强基难度参考；不冒充实题", draft: "（强基参考题草案，自编示例）" },
    ],
    [
        MatrixCell { status: "沿用原题", passed: 5, checks: ALL_PASS, selectable: true, selected: true, note: "一阶原题，不改数据", draft: "碰撞后共速的动能损失（原题）" },
        MatrixCell { status: "生成失败", passed: 0, checks: [false; 5], selectable: false, selected: false, note: "本地生成超时；可单格重试", draft: "（生成失败，可单格重试）" },
        MatrixCell { status: "已生成", passed: 5, checks: ALL_PASS, selectable: true, selected: false, note: "设问改为求动能损失；数据不变", draft: "（同类挑战题草案，自编示例）" },
        MatrixCell { status: "未生成", passed: 0, checks: [false; 5], selectable: false, selected: false, note: "四阶难题需先通过三阶", draft: "（未生成）" },
    ],
    [
        MatrixCell { status: "沿用原题", passed: 5, checks: ALL_PASS, selectable: true, selected: true, note: "一阶原题，不改数据", draft: "板块模型中的相对位移（原题）" },
        MatrixCell { status: "已生成", passed: 5, checks: ALL_PASS, selectable: true, selected: false, note: "设问改为求相对位移 x_rel", draft: "（改题试炼题草案，自编示例）" },
        MatrixCell { status: "生成中", passed: 0, checks: [false; 5], selectable: false, selected: false, note: "本地生成中（不画百分比）", draft: "（生成中）" },
        MatrixCell { status: "校验未过", passed: 3, checks: THREE_PASS, selectable: false, selected: false, note: "LaTeX 编译 ×；超纲 ×（不在本章路径）", draft: "（校验未过，不可勾选）" },
    ],
];

/// D-14 演示账号（自编虚构）。
pub const ACCOUNTS: [(&str, &str, &str, &str, &str, bool); 4] = [
    (
        "阿星（虚构）",
        "admin",
        "@axing",
        "上次活动 12-31 23:18",
        "当前账号 · 在线",
        true,
    ),
    (
        "小光（虚构）",
        "member",
        "@xiaoguang",
        "上次活动 12-31 21:40 · 提交了审核",
        "离线",
        false,
    ),
    (
        "阿澈（虚构）",
        "member",
        "@ache",
        "上次活动 12-30 20:02",
        "离线",
        false,
    ),
    (
        "老周（虚构）",
        "member",
        "@laozhou",
        "上次活动 12-29 19:26",
        "离线",
        false,
    ),
];

/// D-18 演示题（10 道自编物理题；第 5 题为《全屏做题区》代表态题目，已验算）。
pub fn exam_questions() -> Vec<ExamQuestionView> {
    let q = |id: &str, form: &str, diff: &str, stem: &str, options: &[(&str, &str)], kp: &str| {
        ExamQuestionView {
            id: id.into(),
            subject: "physics".into(),
            form: form.into(),
            difficulty: diff.into(),
            stem_text: stem.into(),
            options: options
                .iter()
                .map(|(k, v)| ((*k).into(), (*v).into()))
                .collect(),
            knowledge_points: vec![kp.into()],
        }
    };
    vec![
        q(
            "q_exam01",
            "choice",
            "basic",
            "质量 2 kg 的物体以 3 m/s 向东运动，动量大小与方向是？",
            &[
                ("A", "6 kg·m/s，向东"),
                ("B", "6 kg·m/s，向西"),
                ("C", "1.5 kg·m/s，向东"),
                ("D", "0"),
            ],
            "动量",
        ),
        q(
            "q_exam02",
            "choice",
            "basic",
            "物体所受合外力的冲量为零，则它的动量？",
            &[
                ("A", "一定为零"),
                ("B", "大小不变，方向可能改变"),
                ("C", "保持不变（矢量）"),
                ("D", "无法判断"),
            ],
            "动量定理",
        ),
        q(
            "q_exam03",
            "choice",
            "basic",
            "光滑水平面上两球正碰，碰撞过程系统总动量？",
            &[
                ("A", "守恒"),
                ("B", "增大"),
                ("C", "减小"),
                ("D", "先增后减"),
            ],
            "动量守恒",
        ),
        q(
            "q_exam04",
            "choice",
            "basic",
            "动量守恒的条件是？",
            &[
                ("A", "系统不受力"),
                ("B", "系统所受合外力为零"),
                ("C", "系统动能不变"),
                ("D", "只有重力做功"),
            ],
            "动量守恒",
        ),
        q(
            "q_exam05",
            "solution",
            "medium",
            "质量 M = 2 kg 的小车静止在光滑水平面上，质量 m = 1 kg 的物块以 v₀ = 6 m/s 的水平速度滑上小车。物块与小车间的动摩擦因数 μ = 0.2，小车足够长，g 取 10 m/s²。\n求：\n(1) 物块与小车最终的共同速度大小；\n(2) 物块在小车上滑行的距离。",
            &[],
            "动量守恒",
        ),
        q(
            "q_exam06",
            "choice",
            "basic",
            "质量 1 kg 的小球以 4 m/s 水平撞墙、以 3 m/s 原路弹回，取初速度方向为正，动量变化量为？",
            &[
                ("A", "−7 kg·m/s"),
                ("B", "−1 kg·m/s"),
                ("C", "7 kg·m/s"),
                ("D", "1 kg·m/s"),
            ],
            "动量定理",
        ),
        q(
            "q_exam07",
            "choice",
            "basic",
            "在光滑水平面上，A 球以 4 m/s 与静止的 B 球正碰后共速，若 m_A = 1 kg、m_B = 3 kg，共同速度为？",
            &[
                ("A", "1 m/s"),
                ("B", "2 m/s"),
                ("C", "3 m/s"),
                ("D", "4/3 m/s"),
            ],
            "动量守恒",
        ),
        q(
            "q_exam08",
            "choice",
            "medium",
            "弹性碰撞中，两物体质量相等、一静一动，碰后两物体？",
            &[
                ("A", "交换速度"),
                ("B", "一起运动"),
                ("C", "都静止"),
                ("D", "速度都减半"),
            ],
            "碰撞",
        ),
        q(
            "q_exam09",
            "solution",
            "medium",
            "质量 m = 2 kg 的滑块以 v₀ = 5 m/s 沿光滑水平面滑上静止的木板（质量 M = 3 kg），两者间动摩擦因数 μ = 0.4，g = 10 m/s²。求共同速度大小。",
            &[],
            "动量守恒",
        ),
        q(
            "q_exam10",
            "choice",
            "basic",
            "下列现象中，系统动量近似守恒的是？",
            &[
                ("A", "子弹射入木块，时间极短"),
                ("B", "物体沿粗糙斜面下滑"),
                ("C", "汽车刹车"),
                ("D", "苹果自由下落"),
            ],
            "动量守恒",
        ),
    ]
}

/// D-18 演示初始作答（第 1、2、3、4、6、7、8 题已答；第 5 题存疑；第 9、10 题未答）。
pub fn exam_demo_state() -> (Vec<(usize, &'static str)>, Vec<usize>) {
    (
        vec![
            (0, "A"),
            (1, "C"),
            (2, "A"),
            (3, "B"),
            (5, "A"),
            (6, "A"),
            (7, "A"),
        ],
        vec![4],
    )
}

/// D-18 演示草稿（第 5 题已存的作答草稿）。
pub const EXAM_DEMO_DRAFT: &str = "(1) 水平方向动量守恒：m v₀ = (M + m) v → v = 6 / 3 = 2 m/s。\n(2) 由能量守恒：μ m g d = ½ m v₀² − ½ (M + m) v² = 18 − 6 = 12 J → d = 12 / 2 = 6 m。";

/// D-13 演示「我的关联」占位（本地概念扩展）。
pub const QT_MY_LINKS: &str = "回响 2 题 · 掌握度 62% · 我的笔记 1";
