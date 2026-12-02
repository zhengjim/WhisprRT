## 变更说明
- 简要描述本次 PR 解决的问题或新增的功能。

## 关联 Issue
- Closes #

## 自查清单
- [ ] 使用 4 个空格缩进并遵循项目代码规范
- [ ] 未在代码中引入 `pyproject.toml` 之外的未声明第三方依赖
- [ ] 前端动态内容严格使用 `textContent` 渲染（无 XSS 风险）
- [ ] 已补充或更新对应的单元测试
- [ ] 本地运行 `uv run python -m unittest discover -s tests -v` 与 `node --test tests/test_frontend_segments.js` 全部通过
