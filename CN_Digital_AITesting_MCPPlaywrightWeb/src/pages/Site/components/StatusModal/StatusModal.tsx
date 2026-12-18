import React from 'react';
import { Modal, Table, Tooltip } from 'antd';
import styles from './StatusModal.module.less';

// 定义组件属性类型
interface StatusModalProps {
    visible: boolean;
    statusData: StatusCase[];
    onCancel: () => void;
}

// 测试用例接口定义，根据后端数据格式调整
interface StatusCase {
    TestSteps: string;
    ExpectResult: string;
    ActualResult: string;
    // 将 Url 和其他可能缺失的属性标记为可选
    Url?: string;
    Id?: string;
    TestCase?: any; // 根据实际情况定义类型
}

const StatusModal: React.FC<StatusModalProps> = ({
    visible,
    onCancel,
    statusData
}) => {
    // 格式化表格数据，添加唯一键
    const formattedData = statusData.map((item, index) => ({
        ...item,
        key: item.Id || index.toString(), // 使用后端ID作为key，没有则用索引
        // 映射到Table需要的字段名
        TestCaseDetail: item.TestSteps,
        ExpectedResult: item.ExpectResult,
        RunResult: item.ActualResult
    }));

    const columns = [
        {
            title: 'Test Steps',
            dataIndex: 'TestCaseDetail',
            key: 'TestCaseDetail',
            width: 400,
            render: (html: string) => {
                return (
                    <Tooltip
                        placement="topLeft"
                        overlayClassName={styles.customTooltip}
                        overlayStyle={{ maxWidth: 500 }}
                        title={
                            <div
                                className={styles.richTextContent}
                                dangerouslySetInnerHTML={{ __html: html || '' }}
                            />
                        }
                    >
                        <div
                            className={styles.truncatedContent}
                            dangerouslySetInnerHTML={{ __html: html || '' }}
                        />
                    </Tooltip>
                );
            },
        },
        {
            title: 'Expected Results',
            key: 'ExpectedResult',
            dataIndex: 'ExpectedResult',
            width: 800,
            render: (html: string) => {
                return (
                    <Tooltip
                        placement="topLeft"
                        overlayClassName={styles.customTooltip}
                        overlayStyle={{ maxWidth: 500 }}
                        title={
                            <div
                                className={styles.richTextContent}
                                dangerouslySetInnerHTML={{ __html: html || '' }}
                            />
                        }
                    >
                        <div
                            className={styles.truncatedContent}
                            dangerouslySetInnerHTML={{ __html: html || '' }}
                        />
                    </Tooltip>
                );
            },
        },
        {
            title: 'Run Results',
            dataIndex: 'RunResult',
            key: 'RunResult',
            render: (RunResult: string) => {
                try {
                    // 处理单引号问题并解析JSON
                    const jsonStr = RunResult.replace(/'/g, '"').replace('True', 'true').replace('False', 'false');
                    const resultObj = JSON.parse(jsonStr);
                    console.log('RunResult:', resultObj);

                    // 检查success字段的值
                    return resultObj.status =='passed' ? (
                        <span className={styles.pass}>pass</span>
                    ) : (
                        <span className={styles.fail}>Fail</span>
                    );
                } catch (error) {
                    // 解析失败时的默认处理
                    console.error('Failed to parse RunResult:', error);
                    return <span className={styles.fail}>Fail</span>;
                }
            },
        },
    ];

    return (
        <Modal
            width="1400px"
            open={visible}
            onCancel={onCancel}
            footer={null}
            className={styles.statusModal}
        >
            <div className={styles.title}>Status</div>
            <div className={styles.tableBox}>
                <Table<StatusCase>
                    columns={columns}
                    dataSource={formattedData}
                    pagination={false}
                    scroll={{ y: 700 }}
                    bordered
                />
            </div>
        </Modal>
    );
};

export default StatusModal;    