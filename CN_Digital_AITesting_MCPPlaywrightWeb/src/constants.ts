import type { CSSProperties } from 'react';

export const PROJECT_NAME = 'ai-testing';

/** 品牌主 CTA 渐变（与顶栏导航同款） */
export const ONEFORMA_PRIMARY_GRADIENT =
  'linear-gradient(270deg, #cd128a -15.37%, #00359b 53.85%, #0452bf)';

export const primaryCtaButtonStyle: CSSProperties = {
  backgroundImage: ONEFORMA_PRIMARY_GRADIENT,
  backgroundColor: 'transparent',
  /** 与 antd 默认按钮的 `lineWidth` 边框占位一致，避免 `border: none` 导致与 Cancel 视觉尺寸不一致 */
  border: '1px solid transparent',
  color: '#fff',
};

/** 与 `global.css` 中 `.primary-cta-gradient` 配套，避免 antd primary hover 盖掉渐变 */
export const PRIMARY_CTA_GRADIENT_CLASS = 'primary-cta-gradient';

/** Modal 底部 Cancel + 主操作成对出现时统一尺寸（对齐 `antdConfig` Button.controlHeight: 44） */
export const modalFooterPairedButtonStyle: CSSProperties = {
  height: 44,
  minWidth: 100,
  boxSizing: 'border-box',
};

export const LOCALSTORAGE_USER = 'ai-testing-user-token';
export const LOCALSTORAGE_USER_INFO = 'ai-testing-user-info';

/** 测试用例平台（与后端 createOrUpdateTest 的 platform 字段对齐，0=Web 为默认值） */
export enum TEST_PLATFORM {
  WEB = 0,
  ANDROID_NATIVE = 1,
  ANDROID_HYBRID = 2,
  IOS_NATIVE = 3,
  IOS_HYBRID = 4,
}

/** 创建用例抽屉 Platform 下拉选项 */
export const platformOptions: { value: TEST_PLATFORM; label: string }[] = [
  { value: TEST_PLATFORM.WEB, label: 'Web' },
  { value: TEST_PLATFORM.ANDROID_NATIVE, label: 'Android Native' },
  { value: TEST_PLATFORM.ANDROID_HYBRID, label: 'Android Hybrid' },
  { value: TEST_PLATFORM.IOS_NATIVE, label: 'iOS Native' },
  { value: TEST_PLATFORM.IOS_HYBRID, label: 'iOS Hybrid' },
];
