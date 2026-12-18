export type User = {
  UserId: number;
  UserStatus: number;
  IsOnline: number;
  UserName: string;
  RealName: string;
  WebToken: string;
  ApiToken: string;
  IsSystem: number;
  Portrait: string;
  DepartmentId: number;
  DepartmentName: string;
  PositionIds: string;
  RoleIds: string;
  ProjectIds: string;
};

export type LoginParams = {
  userName: string;
  password: string;
};
