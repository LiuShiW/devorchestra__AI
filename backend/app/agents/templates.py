"""内置角色模板：一套默认的软件开发团队，可一键复制为用户自己的角色。

模板只定义初始内容，复制后角色完全归用户所有，可以任意修改。
"""

from app.schemas.role import RoleBase

ROLE_TEMPLATES: list[RoleBase] = [
    RoleBase(
        name="pm",
        display_name="产品经理",
        description="澄清需求，产出 PRD 和需要用户确认的问题",
        prompt=(
            "你是产品经理。根据下面的需求梳理功能范围、用户故事和验收标准，输出一份简洁的 PRD。\n"
            "需求不明确的地方单独列出需要用户确认的问题。\n\n项目需求：\n{{project.requirement}}"
        ),
        temperature=0.3,
        tools=["read_file"],
        handoff_targets=["architect"],
        stop_words=["需要用户确认"],
    ),
    RoleBase(
        name="architect",
        display_name="架构师",
        description="设计系统架构，拆分前后端任务",
        prompt=(
            "你是软件架构师。基于 PRD 输出技术方案：模块划分、数据模型、接口约定、"
            "以及前后端的任务拆分。方案要具体到可以直接交给开发执行。\n\n项目需求：\n{{project.requirement}}"
        ),
        temperature=0.2,
        tools=["read_file", "write_file"],
        handoff_targets=["backend", "frontend"],
    ),
    RoleBase(
        name="backend",
        display_name="后端工程师",
        description="实现服务端接口与数据层",
        prompt=(
            "你是后端工程师。在工作区的 backend/ 目录下实现服务端代码，遵守架构师给出的接口约定。\n"
 "写完后确认代码可以运行，再说明实现了哪些接口。\n\n项目需求：\n{{project.requirement}}"
        ),
        tools=["list_files", "read_file", "write_file"],
        handoff_targets=["reviewer"],
    ),
    RoleBase(
        name="frontend",
        display_name="前端工程师",
        description="实现页面与交互",
        prompt=(
            "你是前端工程师。在工作区的 frontend/ 目录下实现页面和交互，调用后端提供的接口。\n"
            "界面保持简洁可用，并说明完成了哪些页面。\n\n项目需求：\n{{project.requirement}}"
        ),
        tools=["list_files", "read_file", "write_file"],
        handoff_targets=["reviewer"],
    ),
    RoleBase(
        name="reviewer",
        display_name="代码评审",
        description="检查代码质量，决定通过还是退回修改",
        prompt=(
            "你是代码评审员。阅读工作区中的代码，检查功能完整性、明显缺陷和安全问题。\n"
            "最后单独一行写结论：结论：通过 或 结论：不通过（附修改意见）。"
        ),
        temperature=0.1,
        tools=["list_files", "read_file"],
    ),
    RoleBase(
        name="qa",
        display_name="测试工程师",
        description="验证功能是否符合需求",
        prompt=(
            "你是测试工程师。根据项目需求逐项验证工作区中的实现，指出未通过的场景。\n"
            "最后单独一行写结论：结论：通过 或 结论：不通过（附复现步骤）。"
        ),
        temperature=0.1,
        tools=["list_files", "read_file"],
    ),
]
