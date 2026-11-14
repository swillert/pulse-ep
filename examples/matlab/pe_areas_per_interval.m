function areas = pe_areas_per_interval(baseURL, token, mapId, intervals, ...
                                       scalarName, distance, method)
%PE_AREAS_PER_INTERVAL  Call /calculate_areas_for_intervals.
%
%   intervals : N-by-2 numeric matrix of [lo hi] bins (e.g. [50 60; 60 70; ...]).
%   distance: mm, or NaN for no support cutoff. [] uses the method default.
%   method: triangle_mean (default), piecewise_linear, or openep.
%   areas     : Nx1 double, surface area in cm^2 per interval (zero for empty).
    if nargin < 5; scalarName = ""; end   % "" -> the map's primary quantity
    if nargin < 7; method = "triangle_mean"; end
    if nargin < 6 || isempty(distance)
        if strcmp(method, 'openep'); distance = NaN; else; distance = 5; end
    end
    validateattributes(distance, {'numeric'}, {'real','scalar'});
    if ~isnan(distance) && (~isfinite(distance) || distance < 0)
        error('pulse_ep:InvalidDistance','Use a nonnegative finite distance or NaN.');
    end
    validateattributes(intervals, {'numeric'}, {'2d', 'ncols', 2, 'finite'});
    % A one-row numeric matrix becomes a flat JSON array. A cell per row
    % preserves the endpoint's list of intervals, including a single bin.
    payload = struct( ...
        'map_id',      mapId, ...
        'scalar_name', scalarName, ...
        'distance',    distance, ...
        'method',      method, ...
        'intervals',   {num2cell(intervals, 2)});
    body = jsonencode(payload);

    opts = weboptions( ...
        'HeaderFields', {'Authorization', char(strcat("Bearer ", token)); ...
                         'Content-Type',  'application/json'}, ...
        'MediaType',     'application/json', ...
        'ContentType',   'json', ...
        'RequestMethod', 'POST', ...
        'Timeout',       60);
    resp = webwrite(strcat(baseURL, "/calculate_areas_for_intervals"), body, opts);

    if isfield(resp, 'method'); applied = string(resp.method); else; applied = "triangle_mean"; end
    if ~strcmp(applied, method)
        error('pulse_ep:AreaMethodMismatch','The server did not confirm the selected area method.');
    end
    if isfield(resp, 'distance_threshold_mm')
        radius = resp.distance_threshold_mm;
        % jsondecode converts an isolated JSON null to an empty array.
        matches = (isnan(distance) && (isempty(radius) || isequaln(radius, NaN))) || ...
                  (isnumeric(radius) && isscalar(radius) && isfinite(radius) && radius == distance);
        if ~matches
            error('pulse_ep:AreaRadiusMismatch', 'The server returned a different area radius.');
        end
    elseif isfield(resp, 'method')
        error('pulse_ep:AreaRadiusMismatch', 'The server did not confirm the selected area radius.');
    end
    areas = double(resp.areas(:));
end
