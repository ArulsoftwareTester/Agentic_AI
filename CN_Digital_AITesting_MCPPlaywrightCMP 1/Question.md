## 问题:
1. Dify workflow 中，返回结果字符限制，无法返回完整的Html DOM 结构，如何解决？
- 将Html DOM 结构写人文件，并上传到后端，然后返回文件路径，Dify节点中再通过文件路径获取Html DOM 结构。
2. Dify workflow 中，无法定义全局变量？
- 每次调用Dify workflow 时，传入唯一的browserId，每次迭代前获取最新的DOMFileURL，执行完脚本后，将DOMFileURL 写人数据库，传入下一次迭代。
3. Workflow 中，Agent 节点策略选择使用Agent 策略（支持 MCP 工具）比MCP Agent 策略稳定性更好，但也无法保证每个测试步骤调用Agent节点时都能Call到自定义的MCP工具
4. 方案二：直接通过API方式调用MCP工具，确保每个测试步骤都能Call到自定义的MCP工具。
5. 修改迭代逻辑，如果上一个测试步骤失败，跳过当前测试步骤，不执行模型生成脚本节点，节省Tokens。
6. 在使用大模型优化测试用例节点，虽然两次输入一样，提示词模板也一样，但是大模型每次的理解输出不一样，比如：604929484632104940 和604929484632104941
![alt text](image.png)
7. 用户输入的测试步骤是给机器看的，要尽量细化，原子化步骤，方便AI模型理解，这样生成的脚本才能相对准确。
8. 工作流测试步骤迭代数组，长度最多30
9. 大模型生成的Playwright脚本有错误的语法，比如page.locator('div.view-po[data-e2e="view-po-card"]', timeout=15000) 