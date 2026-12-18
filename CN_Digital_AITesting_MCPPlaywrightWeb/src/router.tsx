import { Routes, Route } from 'react-router-dom';
import { withSuspense, routes, type RouteItem } from './routes/routes.config';

const renderRoutes = (routesArr: RouteItem[]) =>
  routesArr.map(({ children, element, index, ...route }, idx) =>
    children ? (
      <Route key={route.path || idx} {...route} element={withSuspense(element)}>
        {renderRoutes(children)}
      </Route>
    ) : index ? (
      <Route
        key={route.path || 'index'}
        index
        element={withSuspense(element)}
      />
    ) : (
      <Route
        key={route.path || idx}
        {...route}
        element={withSuspense(element)}
      />
    ),
  );

const AppRoutes = () => <Routes>{renderRoutes(routes)}</Routes>;

export default AppRoutes;
