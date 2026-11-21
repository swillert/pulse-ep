root=getenv('OPENEP_TEST_ROOT');addpath(genpath(fullfile(root,'openep-core')));addpath(fullfile(getenv('OPENEP_TEST_REPO'),'examples','matlab'));
base=getenv('PULSE_EP_BASE_URL');token=pe_login(base,getenv('PULSE_EP_USERNAME'),getenv('PULSE_EP_PASSWORD'));
cfg=jsondecode(fileread(fullfile(root,'edges.json')));checks={};
for i=1:numel(cfg)
 c=cfg(i);u=pe_to_openep(base,token,c.id,true,'IncludeSignals',true,'AblationScope','study');s=load(fullfile(root,sprintf('edge%d.mat',c.id)));m=s.userdata;
 assert(getNumPts(u)==c.points);assert(numel(u.electric.tags)==c.points);
 if ~isequaln(u.electric.tags,m.electric.tags); celldisp(u.electric.tags);celldisp(m.electric.tags);end;assert(isequaln(u.electric.tags,m.electric.tags),'tags mismatch');
 if c.points>0
  for field=["egm","egmUni","ecg","egmRef","egmUniX"]
   assert(isequaln(u.electric.(field),m.electric.(field)),'shape/value mismatch %s, points=%d samples=%d',field,c.points,c.samples);
  end
  [traces,~,~]=getEgmsAtPoints(u,'iegm',1,'egmtype','bip','reference','off');assert(isequaln(traces{1},u.electric.egm(1,:)));
 end
 original=u;
 for radius=[0.001 5 50]
  [area,mask,covered]=pe_openep_ablation_area(u,'Radius',radius);
  tr=u.surface.triRep;P=tr.Points;T=tr.ConnectivityList;centroids=(P(T(:,1),:)+P(T(:,2),:)+P(T(:,3),:))/3;
  if c.points==0;expected=false(size(T,1),1);else;expected=any(pdist2(centroids,u.rfindex.tag.X)<radius,2);end
  area2=sum(vecnorm(cross(P(T(expected,2),:)-P(T(expected,1),:),P(T(expected,3),:)-P(T(expected,1),:),2),2,2))/200;
  assert(isequal(mask,expected));assert(abs(area-area2)<1e-10);assert(isequaln(u,original));
  if ~any(expected);assert(isempty(covered));end
 end
 checks{end+1}=struct('points',c.points,'samples',c.samples,'passed',true);
end
fid=fopen(fullfile(root,'edge_results.json'),'w');fprintf(fid,'%s',jsonencode([checks{:}],'PrettyPrint',true));fclose(fid);fprintf('PASS: MATLAB singleton, missing-signal, tag and RF area boundaries\n');
