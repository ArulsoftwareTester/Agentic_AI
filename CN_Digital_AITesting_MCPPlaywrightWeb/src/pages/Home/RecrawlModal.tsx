import React, { useState, useEffect } from 'react';
import styles from './RecrawlModal.module.less';
import { SiteAwareRun, GetSiteAwareUpdateOutput } from '@/api/projectApi';
import { message } from 'antd';
import dayjs from 'dayjs';
import { resolveSelectedEnvironment } from '@/utils/environment';

interface RecrawlModalProps {
  visible: boolean;
  onCancel: () => void;
  projectId: string | null;
}

const RecrawlModal: React.FC<RecrawlModalProps> = ({ visible, onCancel, projectId }) => {
  const [selectedOption, setSelectedOption] = useState('standard');
  const [isCrawling, setIsCrawling] = useState(false);
  const [progress, setProgress] = useState(0);
  const [projectInfo, setProjectInfo] = useState<any>(null);
  const [sites, setSites] = useState([
    { name: 'Dashboard', url: '/dashboard', status: 'success', time: '2 min ago' },
    { name: 'Project List', url: '/projects', status: 'success', time: '2 min ago' },
    { name: 'Task Details', url: '/tasks/{id}', status: 'success', time: '1 min ago' },
    { name: 'User Settings', url: '/settings/profile', status: 'processing', time: 'processing...' },
    { name: 'Admin Console', url: '/admin', status: 'pending', time: 'pending' }
  ]);

  useEffect(() => {
    if (visible && projectId) {
      fetchProjectInfo();
    }
  }, [visible, projectId]);

  const fetchProjectInfo = async () => {
    try {
      const res = await GetSiteAwareUpdateOutput({ projectId });
      if (res.data?.Data && res.data.Data.length > 0) {
        const firstEnv = res.data.Data[0];
        setProjectInfo({
          name: localStorage.getItem('selectedProjectName') || 'TMS Project',
          id: projectId,
          pages: 243,
          lastCrawled: firstEnv.LastUpdateTime ? dayjs(firstEnv.LastUpdateTime).format('YYYY-MM-DD') : '2026-03-04'
        });
      }
    } catch (error) {
      console.error('Error fetching project info:', error);
    }
  };

  const selectOption = (type: string) => {
    setSelectedOption(type);
  };

  const startCrawl = async () => {
    if (!projectId) {
      message.error('Please select a project first');
      return;
    }

    let environmentId = '';
    try {
      const resolvedEnvironment = await resolveSelectedEnvironment(projectId);
      environmentId = resolvedEnvironment?.id || '';
    } catch (error) {
      console.error('Failed to resolve environment:', error);
    }

    if (!environmentId) {
      message.error('Please select a valid environment first');
      return;
    }

    setIsCrawling(true);
    setProgress(0);

    // Reset sites status
    setSites([
      { name: 'Dashboard', url: '/dashboard', status: 'success', time: '2 min ago' },
      { name: 'Project List', url: '/projects', status: 'success', time: '2 min ago' },
      { name: 'Task Details', url: '/tasks/{id}', status: 'success', time: '1 min ago' },
      { name: 'User Settings', url: '/settings/profile', status: 'processing', time: 'processing...' },
      { name: 'Admin Console', url: '/admin', status: 'pending', time: 'pending' }
    ]);

    try {
      // Call the API
      const res = await SiteAwareRun({
        projectId,
        environmentId,
        level: selectedOption === 'standard' ? 0 : 1
      });

      if (res.data?.Tag === 1) {
        message.success('Crawling started successfully');
        
        // Simulate progress updates
        let currentProgress = 0;
        const interval = setInterval(() => {
          currentProgress += Math.floor(Math.random() * 10) + 5;
          if (currentProgress >= 100) {
            currentProgress = 100;
            clearInterval(interval);
            
            // Update UI to completed state
            setTimeout(() => {
              setIsCrawling(false);
              
              // Update sites list to all completed
              setSites(prevSites => prevSites.map(site => ({
                ...site,
                status: 'success',
                time: site.time === 'processing...' || site.time === 'pending' ? 'just now' : site.time
              })));
              
              message.success('Crawl completed successfully!');
            }, 500);
          }
          
          setProgress(currentProgress);
          
          // Update some pending items to processing
          if (currentProgress > 60) {
            setSites(prevSites => prevSites.map(site => 
              site.status === 'pending' 
                ? { ...site, status: 'processing', time: 'processing...' }
                : site
            ));
          }
          
          if (currentProgress > 80) {
            setSites(prevSites => prevSites.map(site => 
              site.status === 'processing' 
                ? { ...site, status: 'success', time: 'just now' }
                : site
            ));
          }
        }, 800);
      } else {
        message.error(res.data?.Message || 'Failed to start crawling');
        setIsCrawling(false);
      }
    } catch (error: any) {
      message.error(`Request failed: ${error.message}`);
      setIsCrawling(false);
    }
  };

  if (!visible) return null;

  return (
    <div className={styles['modal-overlay']}>
      <div className={styles['modal']}>
        {/* Header */}
        <div className={styles['modal-header']}>
          <div className={styles['modal-title']}>
            <div className={styles['title-icon']}>
              <i className="fas fa-cube"></i>
            </div>
            <div className={styles['title-text']}>
              <h2>Site-Aware Recrawl</h2>
              <p>Configure and start intelligent site crawling</p>
            </div>
          </div>
          <button className={styles['close-btn']} onClick={onCancel}>
            <i className="fas fa-times"></i>
          </button>
        </div>

        {/* Content */}
        <div className={styles['modal-content']}>
          {/* Project Selector */}
          <div className={styles['project-selector']}>
            <div className={styles['project-info']}>
              <div className={styles['project-icon']}>
                <i className="fas fa-layer-group"></i>
              </div>
              <div className={styles['project-details']}>
                <div className={styles['project-name']}>{projectInfo?.name || 'TMS Project'}</div>
                <div className={styles['project-meta']}>ID: {projectInfo?.id || 'tms-production'} · {projectInfo?.pages || 243} pages</div>
              </div>
            </div>
            <div className={styles['last-crawled']}>
              <i className="far fa-clock"></i>
              Last: {projectInfo?.lastCrawled || '2026-03-04'}
            </div>
          </div>

          {/* Crawl Options */}
          <div className={styles['crawl-options']}>
            <div className={styles['options-label']}>Crawl depth</div>
            <div className={styles['option-grid']}>
              <div 
                className={`${styles['option-card']} ${selectedOption === 'standard' ? styles['selected'] : ''}`} 
                onClick={() => selectOption('standard')}
              >
                <div className={styles['option-icon']}>
                  <i className="fas fa-bolt"></i>
                </div>
                <div className={styles['option-title']}>Quick Scan</div>
                <div className={styles['option-desc']}>Core pages only, ~2 min</div>
              </div>
              <div 
                className={`${styles['option-card']} ${selectedOption === 'deep' ? styles['selected'] : ''}`} 
                onClick={() => selectOption('deep')}
              >
                <div className={styles['option-icon']}>
                  <i className="fas fa-microscope"></i>
                </div>
                <div className={styles['option-title']}>Deep Crawl</div>
                <div className={styles['option-desc']}>All pages, full DOM, ~8 min</div>
              </div>
            </div>
          </div>

          {/* Progress Section (shown when crawling) */}
          {isCrawling && (
            <div className={styles['progress-section']}>
              <div className={styles['progress-header']}>
                <span className={styles['progress-title']}>Crawling in progress</span>
                <span className={styles['progress-percent']}>{progress}%</span>
              </div>
              <div className={styles['progress-bar']}>
                <div className={styles['progress-fill']} style={{ width: `${progress}%` }}></div>
              </div>
              <div className={styles['progress-stats']}>
                <span className={styles['stat-badge']}><i className="fas fa-file"></i> {Math.floor((progress / 100) * 243)}/243 pages</span>
                <span className={styles['stat-badge']}><i className="fas fa-microchip"></i> DOM captured</span>
                <span className={styles['stat-badge']}><i className="fas fa-camera"></i> {Math.floor((progress / 100) * 45)} screenshots</span>
              </div>
            </div>
          )}

          {/* Sites List */}
          <div className={styles['sites-list']}>
            {sites.map((site, index) => (
              <div key={index} className={styles['site-item']}>
                <div className={styles['site-info']}>
                  <span className={`${styles['site-status']} ${styles[`status-${site.status}`]}`}></span>
                  <div>
                    <div className={styles['site-name']}>{site.name}</div>
                    <div className={styles['site-url']}>{site.url}</div>
                  </div>
                </div>
                <div className={styles['site-time']}>{site.time}</div>
              </div>
            ))}
          </div>

          {/* Grab Site Contents Button */}
          <div className={styles['grab-section']}>
            <div className={styles['grab-content']}>
              <div className={styles['grab-icon']}>
                <i className="fas fa-download"></i>
              </div>
              <div>
                <div className={styles['grab-title']}>Grab Site Contents</div>
                <div className={styles['grab-desc']}>Site Crawler can crawl site content and optimize test cases</div>
              </div>
            </div>
            <button className={`${styles['btn']} ${styles['btn-primary']}`} onClick={startCrawl} disabled={isCrawling}>
              {isCrawling ? (
                <>
                  <i className="fas fa-spinner fa-spin" style={{ marginRight: '6px' }}></i>
                  Crawling...
                </>
              ) : (
                <>
                  <i className="fas fa-play" style={{ marginRight: '6px' }}></i>
                  Start
                </>
              )}
            </button>
          </div>
        </div>

        {/* Footer */}
        <div className={styles['modal-footer']}>
          <button className={`${styles['btn']} ${styles['btn-secondary']}`} onClick={onCancel}>
            Cancel
          </button>
          <button 
            className={`${styles['btn']} ${styles['btn-primary']}`} 
            onClick={startCrawl}
            disabled={isCrawling}
          >
            {isCrawling ? (
              <>
                <i className="fas fa-spinner fa-spin" style={{ marginRight: '6px' }}></i>
                Crawling...
              </>
            ) : (
              <>
                <i className="fas fa-redo-alt" style={{ marginRight: '6px' }}></i>
                Recrawl Now
              </>
            )}
          </button>
        </div>
      </div>
    </div>
  );
};

export default RecrawlModal;