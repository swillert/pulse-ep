% Table 3, row "Point timing and signals", with release 0.7.2: every map of the clinical
% CARTO study, imported with its point-linked recordings through pulse-ep-import-carto.
root=getenv('OPENEP_TEST_ROOT'); repo=getenv('OPENEP_TEST_REPO');
addpath(genpath(fullfile(root,'openep-core'))); addpath(fullfile(repo,'examples','matlab'));
set(groot,'defaultFigureVisible','off');
base=getenv('PULSE_EP_BASE_URL'); token=pe_login(base,getenv('PULSE_EP_USERNAME'),getenv('PULSE_EP_PASSWORD'));
ids=str2num(getenv('PAPER_MAP_IDS')); rows={}; %#ok<ST2NM>
for id=ids
  u=pe_to_openep(base,token,id,true,'IncludeSignals',true);
  row=struct('vertices',size(u.surface.triRep.Points,1),'points',getNumPts(u),'points_with_bipolar_signal',0,'samples',0,'sample_rate',NaN,'force_points',0,'accessor_equals_array',[],'tested_points',0,'nleo_output_seconds',[],'duration_samples',[]);
  if isfield(u.electric,'egm') && ~isempty(u.electric.egm)
    has=all(isfinite(u.electric.egm),2); row.points_with_bipolar_signal=nnz(has); row.samples=size(u.electric.egm,2); row.sample_rate=u.electric.sampleFrequency;
    if isfield(u.electric,'force') && isfield(u.electric.force,'force'); row.force_points=nnz(isfinite(u.electric.force.force)); end
    r=u.electric.annotations.referenceAnnot; w=u.electric.annotations.woi;
    valid=has&isfinite(r)&all(isfinite(w),2)&r+w(:,1)>=1&r+w(:,2)<=size(u.electric.egm,2)&getMappingPointsWithinWoI(u);
    idx=find(valid,3);
    if ~isempty(idx)
      [traces,~,~]=getEgmsAtPoints(u,'iegm',idx(1),'egmtype','bip','reference','off'); row.accessor_equals_array=isequaln(traces{1},u.electric.egm(idx(1),:));
    end
    if numel(idx)==3
      v=u; v.electric.names=u.electric.names(idx); v.electric.tags=u.electric.tags(idx); v.electric.egm=u.electric.egm(idx,:);
      for f=["referenceAnnot","mapAnnot","woi"]; v.electric.annotations.(f)=u.electric.annotations.(f)(idx,:); end
      row.tested_points=3; row.nleo_output_seconds=getActivationTime(v,'method','nleo'); row.duration_samples=getElectrogramDuration(v);
    end
  end
  rows{end+1}=row; close all; %#ok<SAGROW>
end
fid=fopen(fullfile(root,'signals_072.json'),'w'); fprintf(fid,'%s',jsonencode(struct('matlab',version,'maps',{rows}),'PrettyPrint',true)); fclose(fid);
run(fullfile(root,'check_edges.m'));
disp('ALL DONE');
