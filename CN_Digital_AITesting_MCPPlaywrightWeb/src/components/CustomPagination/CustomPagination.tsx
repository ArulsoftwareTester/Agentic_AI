import { LeftOutlined, RightOutlined } from '@ant-design/icons';
import { Pagination, Select } from 'antd';
import React, { useMemo } from 'react';
import { PROJECT_NAME } from '@/constants';
import styles from './CustomPagination.module.less';

const prefixCls = `${PROJECT_NAME}-pagination`;

interface IProps {
  current?: number;
  pageSize?: number;
  total?: number;
  align?: 'end' | 'start' | 'center' | undefined;
  onChange?: (page: number, pageSize: number) => void;
  showSizeChanger?: boolean;
  showQuickJumper?: boolean;
  pageSizeOptions?: string[];
  showTotal?: (total: number) => string;
  className?: string;
  /**
   * 仅展示首 3 页、末页，中间省略号；当前页在 (3, 末页) 之间时插入当前页。
   * 用于底部有固定浮层时缩短页码条。
   */
  compactPageAnchors?: boolean;
}

const alignToJustify: Record<NonNullable<IProps['align']>, React.CSSProperties['justifyContent']> = {
  start: 'flex-start',
  end: 'flex-end',
  center: 'center',
};

function calcAllPages(total: number, pageSize: number) {
  const ps = pageSize || 10;
  return Math.max(1, Math.ceil((total || 0) / ps));
}

/** 首 3 页 + 末页 + 必要时中间当前页，页码间用省略号 */
function buildCompactTokens(current: number, allPages: number): (number | 'ellipsis')[] {
  if (allPages <= 4) {
    return Array.from({ length: allPages }, (_, i) => i + 1);
  }
  const set = new Set([1, 2, 3, allPages]);
  if (current > 3 && current < allPages) {
    set.add(current);
  }
  const sorted = [...set].sort((a, b) => a - b);
  const out: (number | 'ellipsis')[] = [];
  let prev = 0;
  for (const p of sorted) {
    if (prev > 0 && p - prev > 1) {
      out.push('ellipsis');
    }
    out.push(p);
    prev = p;
  }
  return out;
}

export const CustomPagination: React.FC<IProps> = ({
  current = 1,
  pageSize = 10,
  total = 0,
  align = 'end',
  onChange,
  showSizeChanger = true,
  showQuickJumper = true,
  pageSizeOptions = ['10', '20', '50', '100'],
  showTotal = (t) => `${t} Total`,
  className,
  compactPageAnchors = false,
}) => {
  const wrapStyle = useMemo(
    () => ({ justifyContent: alignToJustify[align ?? 'end'] }),
    [align],
  );

  const allPages = useMemo(() => calcAllPages(total, pageSize), [total, pageSize]);

  const compactTokens = useMemo(
    () => (compactPageAnchors ? buildCompactTokens(current, allPages) : []),
    [compactPageAnchors, current, allPages],
  );

  const mergedPageSizeOptions = useMemo(() => {
    const nums = pageSizeOptions.map((o) => Number(o));
    if (!nums.includes(pageSize)) {
      return [...nums, pageSize].sort((a, b) => a - b);
    }
    return nums;
  }, [pageSizeOptions, pageSize]);

  const handlePageSizeChange = (nextSize: number) => {
    const nextAll = calcAllPages(total, nextSize);
    const nextPage = Math.min(current, nextAll);
    onChange?.(nextPage, nextSize);
  };

  if (compactPageAnchors) {
    const hasPrev = current > 1;
    const hasNext = current < allPages;

    return (
      <div className={`${styles.customPagination} ${className ?? ''}`} style={wrapStyle}>
        <ul className={`${styles.paginationRoot} ${prefixCls}`}>
          {showTotal ? (
            <li className={`${prefixCls}-total-text`}>
              <span className={styles.totalText}>{showTotal(total)}</span>
            </li>
          ) : null}

          {showSizeChanger ? (
            <li className={`${prefixCls}-options`} style={{ display: 'contents' }}>
              <Select
                size="middle"
                className={`${prefixCls}-options-size-changer`}
                value={pageSize}
                options={mergedPageSizeOptions.map((o) => ({
                  value: o,
                  label: `${o} 条/页`,
                }))}
                onChange={(v) => handlePageSizeChange(Number(v))}
                aria-label="每页条数"
              />
            </li>
          ) : null}

          <li
            className={`${prefixCls}-prev${!hasPrev ? ` ${prefixCls}-disabled` : ''}`}
            onClick={() => hasPrev && onChange?.(current - 1, pageSize)}
            onKeyDown={(e) => {
              if ((e.key === 'Enter' || e.key === ' ') && hasPrev) {
                e.preventDefault();
                onChange?.(current - 1, pageSize);
              }
            }}
            tabIndex={hasPrev ? 0 : undefined}
            aria-disabled={!hasPrev}
          >
            <button
              type="button"
              className={`${prefixCls}-item-link`}
              disabled={!hasPrev}
              tabIndex={-1}
              aria-label="上一页"
            >
              <LeftOutlined />
            </button>
          </li>

          {compactTokens.map((tok, idx) =>
            tok === 'ellipsis' ? (
              <li
                key={`e-${idx}`}
                className={`${prefixCls}-item ${prefixCls}-item-disabled ${styles.compactEllipsis}`}
                aria-hidden
              >
                <span className={`${prefixCls}-item-ellipsis`}>{'\u2022\u2022\u2022'}</span>
              </li>
            ) : (
              <li
                key={tok}
                className={`${prefixCls}-item${current === tok ? ` ${prefixCls}-item-active` : ''}`}
                onClick={() => onChange?.(tok, pageSize)}
                onKeyDown={(e) => {
                  if (e.key === 'Enter' || e.key === ' ') {
                    e.preventDefault();
                    onChange?.(tok, pageSize);
                  }
                }}
                tabIndex={0}
                title={`第 ${tok} 页`}
              >
                <a rel="nofollow" onClick={(e) => e.preventDefault()}>
                  {tok}
                </a>
              </li>
            ),
          )}

          <li
            className={`${prefixCls}-next${!hasNext ? ` ${prefixCls}-disabled` : ''}`}
            onClick={() => hasNext && onChange?.(current + 1, pageSize)}
            onKeyDown={(e) => {
              if ((e.key === 'Enter' || e.key === ' ') && hasNext) {
                e.preventDefault();
                onChange?.(current + 1, pageSize);
              }
            }}
            tabIndex={hasNext ? 0 : undefined}
            aria-disabled={!hasNext}
          >
            <button
              type="button"
              className={`${prefixCls}-item-link`}
              disabled={!hasNext}
              tabIndex={-1}
              aria-label="下一页"
            >
              <RightOutlined />
            </button>
          </li>
        </ul>
      </div>
    );
  }

  return (
    <div className={`${styles.customPagination} ${className ?? ''}`} style={wrapStyle}>
      <Pagination
        rootClassName={styles.paginationRoot}
        current={current}
        pageSize={pageSize}
        total={total}
        onChange={onChange}
        onShowSizeChange={onChange}
        showSizeChanger={showSizeChanger}
        showQuickJumper={showQuickJumper}
        pageSizeOptions={pageSizeOptions}
        showTotal={showTotal ? (t) => <span className={styles.totalText}>{showTotal(t)}</span> : undefined}
      />
    </div>
  );
};
