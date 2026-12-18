// types.ts

// TestCase 接口定义了一个测试用例应该包含哪些字段和数据类型。
export interface TestCase {
  id: string; // 测试用例的唯一标识符
  name: string; // 测试用例名称
  module: string; // 所属模块名称
  priority: string; // 测试用例优先级
  preconditions: string; // 前置条件
  testSteps: string; // 测试步骤
  expectedResults: string; // 预期结果
  actualResults: string; // 实际结果
  testDate: string; // 测试日期
}

// TestSuite 接口定义了一个测试套件应该包含哪些字段和数据类型。
export interface TestSuite {
  id: string; // 测试套件的唯一标识符
  name: string; // 测试套件名称
  description: string; // 描述信息
  casesCount: number; // 包含的测试用例数量
  lastUpdate: string; // 最后更新时间
}
