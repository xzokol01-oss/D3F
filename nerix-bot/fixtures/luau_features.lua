--!strict
export type Config = {
    name: string,
    retries: number?,
}

local function compute(cfg: Config, values: { number }): number
    local total: number = 0
    for _, v: number in ipairs(values) do
        if v < 0 then
            continue
        end
        total += v
    end
    local label = `name={cfg.name},total={total}`
    local flag = if total > 10 then "high" else "low"
    print(label, flag)
    return (total :: number)
end

return compute({ name = "demo" }, { 3, -1, 12 })
