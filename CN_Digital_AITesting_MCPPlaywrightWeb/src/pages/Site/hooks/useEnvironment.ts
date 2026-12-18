import { useState, useEffect } from 'react';
import { message } from 'antd';
import { useLocation, useNavigate, useSearchParams } from 'react-router-dom';
import {
    GetPageListJsonAgentAccountSecret,
} from '@/api/projectApi';
import { resolveSelectedEnvironment } from '@/utils/environment';
import {
    getProjectIdFromUrlOrStorage,
    mergeSearchParams,
    persistEnvironmentSelection,
    persistProjectId,
    ROUTE_PARAM_KEYS,
} from '@/utils/routeContext';

export function useEnvironment() {
    const location = useLocation();
    const navigate = useNavigate();
    const [searchParams] = useSearchParams();
    const [environmentId, setEnvironmentId] = useState<string>('');
    const [accountCount, setAccountCount] = useState<number>(0);

    const syncEnvironmentToUrl = (nextEnvironmentId: string) => {
        const projectId = getProjectIdFromUrlOrStorage(searchParams);
        const nextParams = mergeSearchParams(location.search, {
            [ROUTE_PARAM_KEYS.projectId]: projectId,
            [ROUTE_PARAM_KEYS.environmentId]: nextEnvironmentId,
        });
        navigate(`${location.pathname}?${nextParams.toString()}`, { replace: true });
    };

    const updateEnvironmentId = (nextEnvironmentId: string) => {
        setEnvironmentId(nextEnvironmentId);
        persistEnvironmentSelection(nextEnvironmentId);
        syncEnvironmentToUrl(nextEnvironmentId);
    };

    useEffect(() => {
        const fetchAndSetEnvironmentId = async () => {
            const projectId = getProjectIdFromUrlOrStorage(searchParams);
            const urlEnvironmentId = searchParams.get(ROUTE_PARAM_KEYS.environmentId);
            if (projectId) {
                persistProjectId(projectId);
            }

            try {
                const resolvedEnvironment = await resolveSelectedEnvironment(projectId, urlEnvironmentId);
                if (!resolvedEnvironment) {
                    setEnvironmentId('');
                    return;
                }

                setEnvironmentId(resolvedEnvironment.id);
                const nextParams = mergeSearchParams(location.search, {
                    [ROUTE_PARAM_KEYS.projectId]: projectId,
                    [ROUTE_PARAM_KEYS.environmentId]: resolvedEnvironment.id,
                });
                const nextSearch = nextParams.toString();
                if (nextSearch !== searchParams.toString()) {
                    navigate(`${location.pathname}?${nextSearch}`, { replace: true });
                }

                const accountResponse = await GetPageListJsonAgentAccountSecret({
                    pageSize: 1000,
                    pageIndex: 1,
                    environmentId: resolvedEnvironment.id,
                });
                const count = accountResponse?.data?.Total || 0;
                sessionStorage.setItem('accountCount', String(count));
                setAccountCount(count);
            } catch (error) {
                console.error('初始化环境或账号失败:', error);
                message.error('Failed to load environment or account list.');
            }
        };

        fetchAndSetEnvironmentId();
    }, [location.pathname, location.search, navigate, searchParams]);

    return {
        environmentId,
        setEnvironmentId: updateEnvironmentId,
        accountCount,
    };
}
